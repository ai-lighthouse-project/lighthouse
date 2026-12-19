"""An app's manifest: its `app.toml`, read and checked (DESIGN.md, "Apps: the platform"), as plain data: what an app,
the platform and the panel kit read alike.

    load(folder)            the manifest of the app in `folder` (its app.toml), its files checked to be there
    parse(data, folder)     the same from the TOML's data, already read
    Manifest                what the manifest says: name, label, version, instances, access, on_task, backend, panel
                            (its entry; and, 1.3, whether it has a small form of its own, `compact`, and its `popups`),
                            tools, events,
                            the intents it handles, the links to it it opens (links.py), its schedules
                            (schedules.py), its settings (Setting), its capabilities, what agents are told of it
    setting_value(s, v)     `v` as setting `s` takes it (a path's "~" left as it is); ValueError: not one it takes
    tool_name(app, tool)    a tool's name as agents see it: <app>_<tool>
    split_tool_name(name)   the reverse, given the apps there are
    too_new(manifest)       why a platform speaking this protocol can't run it (its `lighthouse` asks a newer one), or None

(1.4) What it adds to the shared screen without a panel -- its CONTRIBUTIONS (contributions.py; README.md,
"Contributions"): its [[commands]] (Command: run by its backend's `command` handler), [[menus]] (Menu: a command offered
at one of Lighthouse's contribution points, where its `when` holds), [[badges]] (Badge: a mark on actors' rows, badges.set)
and [[status]] (StatusItem: an item of the top bar, status.set); and where its panel draws (`slot`: SLOTS, the screen's
own places a first party app's alone).

An app's events are ag's, said here as plain data: each [[events]] table an EventDef of PropertyDefs, with the names
and flags of ag's EventType and Property. The server declares them to the log service as its own EventTypeSpecs, plain
data (its app_events.py's `event_types`); and what it inserts is ag's insert shape. (1.5) Its context source
([context_source], ContextSourceDef) is run by the agent layer; [[pollers]] (PollerDef), ag's pollers before it, are
still read, so a 1.x manifest stays valid, and run by nothing. (1.6) An app whose manifest has [executor] serves
agents' machine tools: no agent is offered its tools by name, and it may insert `file_touched` (EXECUTOR_TYPES).

A manifest that says something the host doesn't know is refused, not read past: a capability the host can't show the
user before it is granted, or a key in the wrong place, is a ManifestError naming where it is. Its format is data, read
here: data/manifest.schema.json (its keys at each place, its enums and patterns: what this module's tables are made
of) and data/capabilities.json (CAPABILITIES); what no schema says is checked here too -- the rules README.md lists
("The manifest"), and vectors/manifest.json pins both. Standard library only: an app reads its own manifest with nothing
of the platform's or ag's."""

import json
import os
import re
import sys
try:
    import tomllib
except ModuleNotFoundError:  # Python before 3.11: an app placed on another machine runs there on its python3 (3.9 at
    tomllib = None           # least), and never reads a manifest; `load` says what it needs
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import contributions as _contributions
from . import links as _links
from . import read_data
from .definition import PROTOCOL
from .schedules import Schedule
from .schedules import parse as _schedule

FILE = "app.toml"
#: app.toml's format, as JSON Schema (data/manifest.schema.json): the tables below are read from it.
SCHEMA: Dict[str, Any] = read_data("manifest.schema.json")
_TOP, _DEFS = SCHEMA["properties"], SCHEMA["$defs"]


def _keys(table: Dict[str, Any]) -> Tuple[str, ...]:
    """The keys a table of the schema takes, in its order."""
    return tuple(table["properties"])


#: An app's name: what its tools and event types start with, its panel's origin (<name>.localhost) and its folder.
NAME = re.compile(_DEFS["app_name"]["pattern"])
#: A tool's own name, and the part of an event type's name after "<app>.".
PART = re.compile(_DEFS["part"]["pattern"])
#: The longest a tool's name may be as agents see it (<app>_<tool>): the Messages API's and MCP clients' limit.
TOOL_NAME_MAX = 64
#: A property's name, as ag's (lighthouse.agents.context.interface.event.PROPERTY_NAME).
PROPERTY_NAME = re.compile(_DEFS["property_name"]["pattern"])
#: The protocol version a manifest's `lighthouse` names: "<major>.<minor>".
LIGHTHOUSE_VERSION = re.compile(r"^(\d+)\.(\d+)$")
#: The argument the host adds to every tool: which instance, for an agent attached to more than one of the app's.
INSTANCE_ARG = "instance"

#: How many instances of an app there are: one per gatherer, one per folder, one per git checkout, one per git
#: repository (its worktrees share it), or any number.
INSTANCES: Tuple[str, ...] = tuple(_TOP["instances"]["enum"])
#: Who may use an app's instances (lighthouse/platform/src/relationships/access/access.ts, checked at every call): the agents in the same task as the
#: instance ("task"), or every agent of the instance's group ("group"). A coordinator agent may use every instance of
#: the groups it is over, either way. A "task" app's instructions go in the agent's own instructions when it starts
#: able to use one (the harness's `instruction_args`); a "group" app's in its MCP server's, for every agent.
ACCESS: Tuple[str, ...] = tuple(_TOP["access"]["enum"])
#: The older key `offer`, read as `access`: "always" -> "group", "attached" -> "task".
OFFERS = {"always": "group", "attached": "task"}
#: What the platform does with an app the user adds to an actor or a task ("+" on its row, an app's row dragged onto
#: it, a link opened for an actor): "join", the app put in the task, its agents attached (a "task" app's default);
#: "folder", the app opened at the actor's directory and shown with the task, not put in it (none attached); "no", it
#: isn't added at all (a "group" app's default). A "group" app is in no task, so never "join". The user may choose
#: otherwise, app by app, on the Apps page (application_layer/server/app_policy.py).
ON_TASK: Tuple[str, ...] = tuple(_TOP["on_task"]["enum"])
#: Names no app may take: the tools agents are given for the apps themselves are named <name>_<what> (`apps_list`,
#: `platform_ls`: lighthouse/platform/src/agents/told.ts's AG_TOOLS), as an app's are <app>_<tool>.
RESERVED: Tuple[str, ...] = tuple(_TOP["name"]["not"]["enum"])
#: Who answers a tool's calls: the app's backend, or its open panel (the call waits for one to be open).
HANDLED_BY: Tuple[str, ...] = tuple(_DEFS["tool"]["properties"]["handled_by"]["enum"])
#: (1.13) What the platform answers a call of a tool with no response, where its manifest gives no `reply`.
DEFAULT_REPLY: str = _DEFS["tool"]["properties"]["reply"]["default"]
#: (1.13) The access of an app for every agent: its tools offered to, and its instructions told to, every agent --
#: an app that comes with Lighthouse's alone (capabilities.py's install refusal).
ALL = "all"
#: The accesses whose app is in no task: every agent of a group may use it ("group"), or every agent ("all").
NO_TASK: Tuple[str, ...] = ("group", ALL)
#: The properties the host puts on every app event itself, which an app's event type does not declare: the app's name,
#: the instance's id, and the agent's channel -- identifying, as on every type of ag's that carries it.
HOST_PROPERTIES = (("app", True, False), ("instance", False, False), ("channel", False, True))   # (name, required,
                                                                                                    #  identifies)
HOST_PROPERTY_NAMES = tuple(p[0] for p in HOST_PROPERTIES)          # (the schema's: an event's properties not these)
#: The event types any app may insert besides its own: those ag's policy already shows agents (its poller doc's
#: advice), so no policy changes for an app. An app's pollers output these only, as ag requires of any poller.
CONTEXT_TYPES = ("context_stream", "environment_update")
#: (1.6) The event types an executor ([executor]) may insert besides, in its caller's channel, with the `context`
#: capability: `file_touched`, what each of its calls read and changed (the shape apps/executor/executor/records.py's
#: `touched` makes), which Chat's Files view and the Files app read as the harness's own tools' records.
EXECUTOR_TYPES = ("file_touched",)
#: The records the host keeps of each app: an instance opened, named by the user or closed, an agent attached or
#: detached, what an agent was told of a change of the instances it may use (`app_access`: lighthouse/platform/src/relationships/access/access.ts), a
#: tool call it passed to the app, and a notification it sent the user and its end (`notify` capability:
#: NOTICE_TYPES). Records like the harness's: no policy groups them, and no agent is shown them. An app reads its own;
#: no app inserts them.
HOST_RECORDS = ("app_opened", "app_closed", "app_attached", "app_detached", "app_call", "app_notified",
                "app_notice_settled", "app_named", "app_regrouped", "app_access", "app_machine")
#: A NOTIFICATION an app sends the user, as an agent's `asked` is: open until settled, as `ask_settled` settles that.
#:     app_notified        {id, key, title, text, show, where}: listed by the platform, and where it pops up too
#:                         (SHOWS: "ag", a pop-up in the platform; "system", the computer's notification; none: only
#:                         listed) and where in the app a click on it
#:                         takes the user (`where`, the app's own JSON, handed back to its panel); a newer one of the
#:                         same `key` takes an open one's place
#:     app_notice_settled  {id or key, how}: it no longer asks for the user -- "cleared" by the app, "dismissed" by the
#:                         user -- every open one of that key, with a key
#: Its instance closed settles all of its. Whether the user has seen it is the reader's, as an agent's FINISHED is
#: (the platform's seen.py, the item "app:<instance id>").
NOTICE_TYPES = ("app_notified", "app_notice_settled")
SHOWS = ("ag", "system")
NOTICE_TITLE_CHARS, NOTICE_TEXT_CHARS, NOTICE_KEY_CHARS = 120, 400, 120
NOTICE_WHERE_BYTES = 4000       # the most JSON an app keeps with one for where a click takes the user
#: The intents the host routes, and what each one carries.
INTENTS: Dict[str, str] = {o["const"]: o["description"] for o in _DEFS["handles"]["properties"]["intent"]["oneOf"]}
#: What an app may ask of the host beyond its own events, tools and panel; each shown to the user before it is granted
#: (data/capabilities.json: its words for each; `chat`, the system tier's, a first party app's alone).
CAPABILITIES: Dict[str, str] = {k: c["says"] for k, c in read_data("capabilities.json")["capabilities"].items()}
#: (1.24) A capability's name now -> the key it has had (its name before, still read): the same capability, asked,
#: granted and refused alike (capabilities.json's `names`; DESIGN.md, "Agent, not actor").
CAPABILITY_NAMES: Dict[str, str] = {k: v for k, v in read_data("capabilities.json")["names"].items() if k != "$comment"}
#: ... and the other way: the name an app gives it now, for a key that has one.
NAME_NOW: Dict[str, str] = {v: k for k, v in CAPABILITY_NAMES.items()}
#: The system tier's capabilities after `chat` (step 5: the shell's apps'; `regroup`, step 35: tree.regroup alone, split
#: from `organize` for Chat's Details), each a flag of Capabilities, in its JSON whether asked or not.
SYSTEM_TIER_LATER = ("home", "organize", "regroup", "layout", "config", "manage_apps", "notifications", "coordinate")
#: (1.6) The capabilities after `context`, each a flag of Capabilities: in the manifest's JSON (to_dict) only where
#: asked, so an app's JSON from before says what it said.
NEWER_FLAGS = ("processes", "machines", "agent_files")


#: The kinds of an app's [[settings]] (1.2): text, a path on this computer, on or off, one of its `choices`.
SETTING_TYPES: Tuple[str, ...] = tuple(_DEFS["setting"]["properties"]["type"]["enum"])
#: A setting's `from_config`: the home's config.toml key whose value it takes the first time ("<section>.<key>").
CONFIG_KEY = re.compile(_DEFS["config_key"]["pattern"])
#: (1.4) Where its panel draws (`[panel] slot`): a panel of a task ("panel"), or one of the screen's own places, each a
#: first party app's alone, one app each (SYSTEM_SLOTS): the column at the left, over the whole screen while it is open,
#: the bottom right corner, a new tab's page, every agent's pane (Chat's: a panel a pane, bound to no instance).
SLOTS: Tuple[str, ...] = tuple(_TOP["panel"]["properties"]["slot"]["enum"])
SYSTEM_SLOTS: Tuple[str, ...] = tuple(x for x in SLOTS if x != "panel")
#: (1.4) The name of one of Lighthouse's icons, as a contribution names it.
ICON = re.compile(_DEFS["icon"]["pattern"])
#: (1.4) The longest a badge's value, a status item's text, and either's tip may be, as badges.set and status.set take them.
BADGE_CHARS, STATUS_CHARS, TIP_CHARS = 16, 40, 200


class ManifestError(ValueError):
    """A manifest that can't be used: what is wrong, and where (the file, then the key)."""


#: (1.12) Why a message that wakes its agent is refused without message_agents: waking is messaging it.
WAKES_NEED = "a note that wakes its agent messages it: the app needs the capability message_agents"

#: (1.16) Why a message carrying the user's own words takes no `shared` or `kept`: they are shown as the user wrote them.
OWN_WORDS_WHOLE = "the user's own words are shown as they wrote them: a by_user message takes no shared or kept"


class TooNew(ManifestError):
    """(1.11) A manifest whose `lighthouse` asks a newer protocol, refused as that before anything else of it is read
    (`parse`): its message `too_new`'s words alone, which the user is shown -- not a reader's refusal of a key or a value
    only the newer protocol knows."""


@dataclass(frozen=True)
class PropertyDef:
    """A property of an app's event type, as ag's Property says one: its name; whether every event of the type carries
    it (`required`); whether it tells one event's thread from another's (`identifies`)."""
    name: str
    required: bool = False
    identifies: bool = False


@dataclass(frozen=True)
class EventDef:
    """One of the app's [[events]]: its type's name ("<app>.<what>") and its own properties, as ag's EventType says
    them. The host's (HOST_PROPERTIES) are not among them: every app event carries those."""
    name: str
    properties: Tuple[PropertyDef, ...] = ()


@dataclass(frozen=True)
class Tool:
    """A tool agents call, as MCP describes one: its own `name` (agents see `<app>_<name>`), what it does, and the
    JSON Schema of its arguments. `handled_by` the backend, or the open panel. (1.13) `respond` False: no app answers
    it -- the platform checks a call's arguments against its schema and answers `reply` itself."""
    name: str
    description: str
    input_schema: Dict[str, Any]
    handled_by: str = "backend"
    respond: bool = True
    reply: str = DEFAULT_REPLY
    waits: Optional[str] = None                  # (1.15) its argument saying how many seconds it may wait: first party

    def mcp(self, app: str, label: str = "", exact: bool = False, single: bool = False) -> dict:
        """The tool as an MCP server lists it (`tools/list`): its schema with the host's `instance` argument added --
        but to a tool with no response, which no instance answers, and (`single`, 1.14) to one of an app for every
        agent, which has one --, its description saying whose it is (`label`)."""
        schema = dict(self.input_schema)
        if self.respond and not single:
            schema["properties"] = {**(schema.get("properties") or {}), INSTANCE_ARG: {
                "type": "string",
                "description": "Which one, if you are attached to more than one (its id); else leave out."}}
        return {"name": self.name if exact else tool_name(app, self.name), "inputSchema": schema,
                "description": f"{label}: {self.description}" if label else self.description}


@dataclass(frozen=True)
class Handles:
    """An intent the app takes (INTENTS), and for `open-file` the media types it shows (`image/*`; none: any)."""
    intent: str
    types: Tuple[str, ...] = ()

    def takes(self, intent: str, media_type: Optional[str] = None) -> bool:
        if intent != self.intent:
            return False
        if not self.types or media_type is None:
            return not self.types
        return any(t == media_type or (t.endswith("/*") and media_type.startswith(t[:-1])) for t in self.types)


@dataclass(frozen=True)
class PollerDef:
    """One of the app's ag pollers, as protocol 1.0-1.4 declared them: read, so such a manifest stays valid, and run
    by nothing since 1.5 -- a context source ([context_source], ContextSourceDef) takes their place."""
    name: str
    cls: str
    file: Optional[str] = None
    args: Dict[str, Any] = field(default_factory=dict)

    def catalog(self, folder: Optional[str]) -> dict:
        """Its entry as ag's catalog takes one: `file` made absolute in the app's folder."""
        entry: Dict[str, Any] = {"class": self.cls, "args": dict(self.args)}
        if self.file:
            entry["file"] = os.path.join(folder, self.file) if folder else self.file
        return entry


@dataclass(frozen=True)
class ContextSourceDef:
    """(1.5) Its context source, [context_source] (lighthouse_app.context_source; DESIGN.md "Steps 16-21", 3.6): run by the
    agent layer, not the platform -- `entry` ("module:Class" in the app's folder), the types it puts in (`outputs`),
    whether it is asked before calls (`before_call`), given the conversation's texts (`texts`: the `transcript`
    capability), handed these types as they are stored (`watches`: each named by its `reads` capability), on in every
    group unless turned off (`default`, first party only)."""
    entry: str
    outputs: Tuple[str, ...] = ()
    before_call: bool = True
    texts: bool = False
    watches: Tuple[str, ...] = ()
    default: str = "off"

    def to_dict(self) -> dict:
        return {"entry": self.entry, "outputs": list(self.outputs), "before_call": self.before_call,
                "texts": self.texts, "watches": list(self.watches), "default": self.default}


@dataclass(frozen=True)
class Backend:
    """Where the app's backend runs: `command`, a process of its own speaking Lighthouse's app protocol over its stdin
    and stdout (lighthouse_interface's protocol.py; `["python", "-m", "notepad.backend"]` for a program written with
    lighthouse_app, "python" the app's own environment's, else Lighthouse's); or `python`, a "module:Class" (the server's
    app_backend.App) in the host's process. Neither: an app whose tools its panel answers."""
    python: Optional[str] = None
    command: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Capabilities:
    native_view: bool = False
    reads: Tuple[str, ...] = ()
    uses: Tuple[str, ...] = ()                  # (1.32) the other apps of its group it uses as itself, by name
    files: bool = False
    commands: bool = False
    message_agents: bool = False
    transcript: bool = False
    edit_guard: bool = False
    docs: bool = False
    actors: bool = False
    notify: bool = False
    message_actors: bool = False
    context: bool = False                       # (1.2) its events of the context types: what agents are told
    processes: bool = False                     # (1.6) processes of its own under its machine's supervisor
    machines: bool = False                      # (1.6) the machines the home reaches: added, removed, their ports
    agent_files: bool = False                   # (1.6) its agents' files, through each one's executor
    chat: bool = False                          # the system tier's (definition.SYSTEM_CAPABILITIES): an agent's pane,
                                                # any agent of the home -- a first party app's alone (first_party)
    home: bool = False                          # the system tier's too (SYSTEM_TIER_LATER): the whole home read
    organize: bool = False                      # the home arranged: groups, folders, tasks, actors started, apps opened
    regroup: bool = False                       # (step 35) actors and app windows moved between groups, groups merged
    layout: bool = False                        # what the page shows, seen and changed
    config: bool = False                        # ag's settings (config.toml) and the page's look
    manage_apps: bool = False                   # the apps installed: the app manager
    notifications: bool = False                 # the platform's notifications, said and settled
    coordinate: bool = False                    # (1.14) agents' own tools answered for them: each for the agent whose
                                                # call it answers, while it does (step 37)
    contributions: bool = False                 # the system tier's: drawing other apps' contributions at its places,
                                                # and running a command the user picks there

    def asked(self) -> List[str]:
        """What it asks for, as the user is shown it before granting it."""
        said = []
        if self.native_view:
            said.append(CAPABILITIES["native_view"])
        if self.reads:
            said.append(f"reading these events of the gatherer: {', '.join(self.reads)}")
        if self.uses:
            said.append(f"using these apps of its group as itself: {', '.join(self.uses)}")
        if self.files:
            said.append(CAPABILITIES["files"])
        for k in ("commands", "message_agents", "transcript", "edit_guard", "docs", "actors", "notify", "message_actors",
                  "context", "processes", "machines", "agent_files", "chat", "home", "organize", "regroup", "layout",
                  "config", "manage_apps", "notifications", "coordinate", "contributions"):
            if getattr(self, k):
                said.append(CAPABILITIES[k])
        return said


@dataclass(frozen=True)
class Setting:
    """One of the app's [[settings]] (protocol 1.2): what the user sets for the app on the Apps page, kept by the
    platform per home (lighthouse/platform/src/apps/settings.ts) and read by the app with `settings.get()`, its
    backend told of a change (`settings.on_change`). `type` one of SETTING_TYPES (a choice's `choices` its values);
    `default` its value until the user sets one -- or, `from_config` naming a key of the home's config.toml
    ("platform.browser"), that key's value the first time, where it has one."""
    name: str
    label: str
    type: str = "string"
    default: Any = None
    description: str = ""
    choices: Tuple[str, ...] = ()
    from_config: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "label": self.label, "type": self.type, "default": self.default,
                "description": self.description, "choices": list(self.choices), "from_config": self.from_config}


def setting_value(s: "Setting", value: Any) -> Any:
    """`value` as setting `s` takes it: a string for string and path, a boolean, one of a choice's `choices`; None, its
    default. ValueError, saying what it takes."""
    if value is None:
        return s.default
    if s.type in ("string", "path"):
        if not isinstance(value, str):
            raise ValueError(f"{s.name}: text, not {type(value).__name__}")
        if "\0" in value or len(value) > 4000:
            raise ValueError(f"{s.name}: not a {'path' if s.type == 'path' else 'value'} it takes")
        return value
    if s.type == "boolean":
        if not isinstance(value, bool):
            raise ValueError(f"{s.name}: true or false, not {value!r}")
        return value
    if value not in s.choices:
        raise ValueError(f"{s.name}: one of {', '.join(s.choices)}, not {value!r}")
    return value


@dataclass(frozen=True)
class Command:
    """(1.4) One of its [[commands]]: its own `name`, what the user reads it as (`title`), one of Lighthouse's icons
    (`icon`, "": none), and whether the command palette lists it (`palette`). Run by its backend's `command` handler,
    given what the user picked it on."""
    name: str
    title: str
    icon: str = ""
    palette: bool = True

    def to_dict(self) -> dict:
        return {"name": self.name, "title": self.title, "icon": self.icon, "palette": self.palette}


@dataclass(frozen=True)
class Menu:
    """(1.4) One of its [[menus]]: its command (one of its [[commands]]) offered in the menu of contribution point `on`
    (contributions.MENU_POINTS), where `when` holds of what the menu is on ("": always)."""
    command: str
    on: str
    when: str = ""

    def to_dict(self) -> dict:
        return {"command": self.command, "on": self.on, "when": self.when}


@dataclass(frozen=True)
class Badge:
    """(1.4) One of its [[badges]]: a mark on actors' rows, its value set by badges.set; `title` what it is."""
    name: str
    title: str
    icon: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "title": self.title, "icon": self.icon}


@dataclass(frozen=True)
class StatusItem:
    """(1.4) One of its [[status]] items: shown in the top bar once status.set gives it text; pressed, its `command`
    (one of its [[commands]]; "": none) runs."""
    name: str
    title: str
    icon: str = ""
    command: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "title": self.title, "icon": self.icon, "command": self.command}


@dataclass(frozen=True)
class Asked:
    """`[asked]`: what an agent was asked, as a list of actors and Chat show it, when the app writes its messages
    (DocWriter's prompt, its document's state around the user's words; a line Notes sends, with a note on where it is
    from): in a message holding `when`, the first group of `pattern` (a regular expression), else `otherwise`. A second
    group, if the pattern has one, says where in the app the message came from (a page's title): Chat shows it, with
    the app's label and mark, above the words. A third, which item in the app it is about (a Notes line's id; several
    lines sent together, their ids, ", " between): the app's panel is told it, as what the actor is on now. The words may be read from anywhere in the message, by a
    lookahead, so that the rest can come first: what the list keeps of a message is cut at 600 characters."""
    when: str = ""
    pattern: str = ""
    otherwise: str = ""


@dataclass(frozen=True)
class Message:
    """(1.10) One of its [[messages]]: a message it sends its agents -- the executor's note of a background command's
    end, say -- which it names by `kind` in what it sends (a context_stream note's `said`, or agents.send's `kind`),
    and which Chat draws by its `shape`: "notice", one quiet line, `line` with each {field} filled from the message's
    fields as plain text ("": the words' first line), opened, clicked, at `open` (an ag:// link, its {field}s filled
    too; "": nowhere). (1.11) "yours": the user's own words it carries (its `words` field, else the words the agent was
    given), drawn as the user's message, `line` the source above them; "inline": never in the conversation, the app
    drawing it where it belongs. `by_user`: its words are the user's (a yours message's always), so the message counts
    as the user's -- a turn the user started. (1.12) `wakes`: a note of this kind (a context_stream whose `said` names
    it) wakes its agent -- the message that starts its next turn where its turn is over, else carried by its next model
    call and followed to its turn's end -- as an executor's note of a command's end does; the app needs the capability
    message_agents. (1.16) `shared`: what the group's other agents are shown of it -- "line", a request the user made in
    the app, as its line alone; "none", the app's own work, nothing ("": not given, as before); `kept`: "line", once the
    turn it started is over its agent's own history keeps its line and the agent's answer, not its words ("": whole).
    Neither for a message carrying the user's own words (OWN_WORDS_WHOLE); each in its dict only when given."""
    kind: str
    shape: str = "notice"
    line: str = ""
    open: str = ""
    by_user: bool = False
    wakes: bool = False
    shared: str = ""
    kept: str = ""

    def to_dict(self) -> dict:
        out = {"kind": self.kind, "shape": self.shape, "line": self.line, "open": self.open, "by_user": self.by_user,
               "wakes": self.wakes}
        out.update({key: value for key, value in (("shared", self.shared), ("kept", self.kept)) if value})
        return out


@dataclass(frozen=True)
class Agent:
    """`[agent]`: whether the app can be opened with an agent of its own -- a new agent attached to the new instance
    (not the agent in focus attached); the gatherer's menus list it once, opened that way or alone as the user chose on
    the Apps page (lighthouse/platform/src/apps/settings.ts: with one, until they say not) -- and the name that agent is given ({folder}: the instance's folder's name; {app}: its label). `offered` is the key;
    `start`, its older name, is read too."""
    offered: bool = False
    name: str = "{app} · {folder}"


@dataclass(frozen=True)
class OwnAgentDef:
    """(1.17) One of its [[agents]]: an agent made for each instance as it opens -- the instance's own, named so ({app}:
    its label; {folder}: the instance's folder's name), started once something messages it (DESIGN.md, step 44)."""
    name: str = "{app} · {folder}"


@dataclass(frozen=True)
class DockAction:
    """A shortcut in the app's Dock menu."""
    label: str
    path: str
    new: bool
    where: str

    def to_dict(self) -> dict:
        return {"label": self.label, "path": self.path, "new": self.new, "where": self.where}


@dataclass(frozen=True)
class Manifest:
    """What an app's app.toml says. `folder` is where it was read from (None: parsed from data alone)."""
    name: str
    label: str
    version: str
    description: str = ""
    instances: str = "one"
    access: str = "task"
    on_task: str = "join"                        # ON_TASK: what adding it to an actor or a task does
    exact_tool_names: bool = False               # (1.14) its tools named as written, not <app>_<tool>: first party
    instructions: str = ""
    agent: "Agent" = field(default_factory=lambda: Agent())
    #: (1.17) Its [[agents]], in order.
    agents: Tuple["OwnAgentDef", ...] = ()
    asked: "Asked" = field(default_factory=lambda: Asked())
    #: (1.10) The messages of its own it sends its agents, as Chat draws them: its [[messages]], in order.
    messages: Tuple["Message", ...] = ()
    mark: Optional[str] = None                   # an SVG in its folder: on its menu entry, and on the agent it started
    backend: Backend = field(default_factory=Backend)
    panel: Optional[str] = None
    #: (1.3) Its panel draws a small form of its own when minimized (`[panel] compact = true`): told so (ui.mode), as
    #: tall as it asks (ui.compact_height). False: the page's one-line bar shows in its frame's place.
    compact: bool = False
    #: (1.3) The popups its panel opens (`[panel] popups = ["notes"]`, ui.popup): each its panel's own page, the same
    #: entry, in a frame the page places outside the panel.
    popups: Tuple[str, ...] = ()
    tools: Tuple[Tool, ...] = ()
    events: Tuple[EventDef, ...] = ()         # as declared, its own properties only (the host's added by the host)
    pollers: Tuple[PollerDef, ...] = ()
    #: (1.5) Its context source ([context_source]), or None.
    context_source: Optional[ContextSourceDef] = None
    #: (1.6) Its role as an executor ([executor]): it serves agents' machine tools, which no agent is offered by name.
    executor: bool = False
    handles: Tuple[Handles, ...] = ()
    links: Tuple["_links.Link", ...] = ()     # the `ag://<name>/...` paths its panel opens (links.py)
    dock_actions: Tuple[DockAction, ...] = ()
    remote_links: Optional[str] = None
    schedules: Tuple[Schedule, ...] = ()      # work its backend does on its own, at its times (App.scheduled)
    capabilities: Capabilities = field(default_factory=Capabilities)
    folder: Optional[str] = None
    #: Apps it takes the place of: an instance of one of them -- the app gone (removed, or split into others) -- is
    #: taken over by this one, as its backend says (App.takes_over), the app it was opened as no longer found.
    replaces: Tuple[str, ...] = ()
    #: The protocol version of Lighthouse's it needs ("1.0"), its manifest's `lighthouse`; "" says none (any of the major
    #: the library it is written with speaks). `too_new` refuses one a platform can't run.
    lighthouse: str = ""
    #: What it does with what a group's instance keeps when that group is merged into another (its `folded` handler),
    #: as the merge asks first: one sentence, {from} and {to} the two groups' titles. "" says nothing of its own (the
    #: page says its instance goes, or closes for the other group's).
    folded: str = ""
    #: What the user sets for it on the Apps page (protocol 1.2): its [[settings]], in order.
    settings: Tuple[Setting, ...] = ()
    #: (1.4) Where its panel draws (`[panel] slot`, SLOTS): "panel", or a place of the screen's own (a first party app's).
    slot: str = "panel"
    #: (1.4) What it adds to the shared screen: its [[commands]], [[menus]], [[badges]] and [[status]] items, in order.
    commands: Tuple[Command, ...] = ()
    menus: Tuple[Menu, ...] = ()
    badges: Tuple[Badge, ...] = ()
    status: Tuple[StatusItem, ...] = ()

    def setting(self, name: str) -> Optional[Setting]:
        return next((x for x in self.settings if x.name == name), None)

    def command(self, name: str) -> Optional[Command]:
        """(1.4) Its command of that name, else None."""
        return next((c for c in self.commands if c.name == name), None)

    def offers(self, command: str, point: str) -> bool:
        """(1.4) Whether it offers its command `command` at contribution point `point`: in the palette (its `palette`),
        in a menu its [[menus]] put it in, or on a [[status]] item that names it."""
        c = self.command(command)
        if c is None:
            return False
        if point == "palette":
            return c.palette
        if point == "status":
            return any(x.command == command for x in self.status)
        return any(m.command == command and m.on == point for m in self.menus)

    def added(self) -> List[str]:
        """(1.4) What it adds to the shared screen, in the words the user is shown before installing it."""
        said = []
        for c in self.commands:
            where = [m.on for m in self.menus if m.command == c.name]
            places = (["the command palette"] if c.palette else []) + [
                _PLACES.get(p, p) for p in dict.fromkeys(where)]
            if any(x.command == c.name for x in self.status):
                places.append("its item in the top bar")
            said.append(f"the command \u201c{c.title}\u201d" + (f", in {_and(places)}" if places else ""))
        said += [f"the badge \u201c{b.title}\u201d on agents' rows" for b in self.badges]
        said += [f"\u201c{x.title}\u201d in the top bar" for x in self.status]
        return said

    def link(self, path: str) -> Optional[Tuple["_links.Link", Dict[str, str]]]:
        """The first of its [[links]] a path (%-encoded, as in a link) is of, and its values; None: none."""
        for k in self.links:
            got = k.match(path)
            if got is not None:
                return k, got
        return None

    def told(self) -> str:
        """What agents are told of it: its instructions, then how to link to it (links.told)."""
        return "\n\n".join(t for t in (self.instructions.strip(), _links.told(self)) if t)

    def tool(self, name: str) -> Optional[Tool]:
        """Its tool of that name (its own name, not `<app>_<name>`), else None."""
        return next((t for t in self.tools if t.name == name), None)

    def agent_tool_name(self, t: Tool) -> str:
        """The name agents see its tool `t` by: `<app>_<tool>`, or (1.14, `exact_tool_names`) its own."""
        return t.name if self.exact_tool_names else tool_name(self.name, t.name)

    def event(self, name: str) -> Optional[EventDef]:
        return next((e for e in self.events if e.name == name), None)

    def may_insert(self, type_name: str) -> bool:
        """Whether the app may insert an event of that type: one of its own, or one the policy shows agents -- and, an
        executor's (1.6), `file_touched`."""
        return (type_name in CONTEXT_TYPES or self.event(type_name) is not None
                or (self.executor and type_name in EXECUTOR_TYPES))

    def may_read(self, type_name: str) -> bool:
        """Whether the app may read events of that type: its own, the context types, the host's records of it, and
        those its capabilities name."""
        return (type_name.startswith(self.name + ".") or type_name in CONTEXT_TYPES or type_name in HOST_RECORDS
                or type_name in self.capabilities.reads)

    def panel_path(self) -> Optional[str]:
        """Its panel's entry page on disk, if it has a panel and was read from a folder."""
        return os.path.join(self.folder, self.panel) if self.panel and self.folder else None

    def to_dict(self) -> dict:
        """The manifest as JSON (the host's /api/apps, the remote protocol)."""
        return {
            "name": self.name, "label": self.label, "version": self.version, "description": self.description,
            "instances": self.instances, "access": self.access, "on_task": self.on_task,
            "exact_tool_names": self.exact_tool_names,
            "instructions": self.instructions,
            "agent": {"offered": self.agent.offered, "name": self.agent.name},
            **({"agents": [{"name": a.name} for a in self.agents]} if self.agents else {}),   # (1.17: none, not said)
            "asked": {"when": self.asked.when, "pattern": self.asked.pattern, "otherwise": self.asked.otherwise},
            "messages": [x.to_dict() for x in self.messages],
            "mark": bool(self.mark),
            "backend": {"python": self.backend.python, "command": list(self.backend.command)},
            "panel": self.panel,
            "compact": self.compact,
            "popups": list(self.popups),
            "tools": [{"name": t.name, "description": t.description, "input_schema": t.input_schema,
                       "handled_by": t.handled_by, "respond": t.respond, "reply": t.reply,
                       **({"waits": t.waits} if t.waits is not None else {})} for t in self.tools],
            "events": [{"name": e.name, "properties": [{"name": p.name, "required": p.required,
                                                          "identifies": p.identifies} for p in e.properties]}
                       for e in self.events],
            "pollers": [{"name": p.name, "class": p.cls, "file": p.file, "args": p.args} for p in self.pollers],
            **({"context_source": self.context_source.to_dict()} if self.context_source else {}),
            **({"executor": True} if self.executor else {}),
            "handles": [{"intent": h.intent, "types": list(h.types)} for h in self.handles],
            "links": [{"form": k.form, "about": k.about, **({"paths": True} if k.paths else {})} for k in self.links],
            **({"remote_links": self.remote_links} if self.remote_links is not None else {}),
            **({"dock_actions": [a.to_dict() for a in self.dock_actions]} if self.dock_actions else {}),
            "replaces": list(self.replaces),
            "folded": self.folded,
            "schedules": [s.to_dict() for s in self.schedules],
            "settings": [x.to_dict() for x in self.settings],
            "slot": self.slot,
            "commands": [c.to_dict() for c in self.commands],
            "menus": [m.to_dict() for m in self.menus],
            "badges": [b.to_dict() for b in self.badges],
            "status": [x.to_dict() for x in self.status],
            "capabilities": {"native_view": self.capabilities.native_view, "reads": list(self.capabilities.reads),
                             **({"uses": list(self.capabilities.uses)} if self.capabilities.uses else {}),
                             "files": self.capabilities.files, "commands": self.capabilities.commands,
                             "message_agents": self.capabilities.message_agents,
                             "transcript": self.capabilities.transcript,
                             "edit_guard": self.capabilities.edit_guard,
                             "docs": self.capabilities.docs, "actors": self.capabilities.actors,
                             "notify": self.capabilities.notify,
                             "message_actors": self.capabilities.message_actors,
                             "context": self.capabilities.context,
                             **{k: True for k in NEWER_FLAGS if getattr(self.capabilities, k)},
                             "chat": self.capabilities.chat,
                             **{k: getattr(self.capabilities, k) for k in SYSTEM_TIER_LATER},
                             "contributions": self.capabilities.contributions},
        }


#: (1.4) Each menu point as the user is told an app adds to it.
_PLACES = {"actor.row": "an agent's menu in the list", "actor.pane": "an agent's pane's menu", "task": "a task's menu",
           "tab": "a tab's menu", "panel": "a panel's menu", "notice": "a notification's actions"}


def _and(xs: List[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def too_new(m: "Manifest", protocol: Tuple[int, int] = PROTOCOL) -> Optional[str]:
    """Why a platform speaking `protocol` can't run the app: its manifest's `lighthouse` names another major, or a
    newer minor -- in the words the user is shown, saying which; None: it can (or it names none)."""
    got = LIGHTHOUSE_VERSION.match(m.lighthouse or "")
    if got is None:
        return None
    major, minor = int(got.group(1)), int(got.group(2))
    speaks = "%d.%d" % protocol
    if major != protocol[0]:
        return (f"{m.label} is written for Lighthouse's app protocol {m.lighthouse}, and this Lighthouse speaks {speaks}: "
                f"a different major version. " + ("Update Lighthouse to run it." if major > protocol[0] else
                                                  "It needs updating to run here."))
    if minor > protocol[1]:
        return (f"{m.label} needs Lighthouse's app protocol {m.lighthouse}, and this Lighthouse speaks {speaks}: "
                f"update Lighthouse to run it.")
    return None


def on_task_default(access: str) -> str:
    """What adding an app to an actor or a task does when its manifest doesn't say (ON_TASK): a "task" app joins the
    task; a "group" app, in no task, isn't added."""
    return "no" if access in NO_TASK else "join"


def tool_name(app: str, tool: str) -> str:
    """A tool's name as agents see it."""
    return f"{app}_{tool}"


def split_tool_name(name: str, apps: Iterable[str]) -> Optional[Tuple[str, str]]:
    """(app, tool) of a tool's name as agents see it, the app one of `apps`; None if none matches. The longest app
    name that matches wins, so `a_b` and `a` can both be apps."""
    for app in sorted(apps, key=len, reverse=True):
        if name.startswith(app + "_") and len(name) > len(app) + 1:
            return app, name[len(app) + 1:]
    return None


# ---------------------------------------------------------------- reading


def load(folder: str) -> Manifest:
    """The manifest of the app in `folder`: its app.toml read and checked, with the files it names (its panel's entry,
    its instructions file) found there."""
    path = os.path.join(folder, FILE)
    if tomllib is None:
        raise ManifestError(f"{path}: reading it needs Python 3.11 or later (tomllib); this is Python "
                            f"{sys.version_info[0]}.{sys.version_info[1]}")
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        raise ManifestError(f"{path}: no such file") from None
    except tomllib.TOMLDecodeError as exc:
        raise ManifestError(f"{path}: {exc}") from None
    return parse(data, os.path.abspath(folder), where=path)


def parse(data: Dict[str, Any], folder: Optional[str] = None, where: str = FILE) -> Manifest:
    """The manifest the TOML's `data` says. With `folder`, the files it names are read from there and must exist.
    (1.11) Its `lighthouse` asking a newer protocol: TooNew, in `too_new`'s words, before anything else of it is read -- a
    key or a value only that protocol knows would else be refused in a reader's words, never as "update Lighthouse"."""
    if isinstance(data, dict):
        text = lambda v: v if isinstance(v, str) else ""
        why = too_new(Manifest(name=text(data.get("name")) or FILE, version="0",
                               label=text(data.get("label")) or text(data.get("name")) or FILE,
                               lighthouse=text(data.get("lighthouse"))))
        if why:
            raise TooNew(why)
    r = _Reader(where)
    _known(r, data, "", _keys(SCHEMA))
    name = r.string(data, "name")
    if not NAME.match(name):
        r.fail("name", f"{name!r}: lowercase letters, digits and _, starting with a letter, at most 24")
    if name in RESERVED:
        r.fail("name", f"{name!r} is the platform's own, for its tools and links ({', '.join(RESERVED)})")
    instances = r.string(data, "instances", "one")
    if instances not in INSTANCES:
        r.fail("instances", f"{instances!r}: one of {', '.join(INSTANCES)}")

    if "access" in data and "offer" in data:
        r.fail("offer", "the older name of `access`: give one of them")
    if "offer" in data:
        offer = r.string(data, "offer")
        if offer not in OFFERS:
            r.fail("offer", f"{offer!r}: one of {', '.join(OFFERS)} (the older name of `access`)")
        access = OFFERS[offer]
    else:
        access = r.string(data, "access", "task")
        if access not in ACCESS:
            r.fail("access", f"{access!r}: one of {', '.join(ACCESS)}")
    on_task = r.string(data, "on_task", on_task_default(access))
    if on_task not in ON_TASK:
        r.fail("on_task", f"{on_task!r}: one of {', '.join(ON_TASK)}")
    if on_task == "join" and access in NO_TASK:
        r.fail("on_task", f'"join": an app every agent {"of its group " if access == "group" else ""}may use '
                          f'(access "{access}") is in no task -- folder or no')
    exact = r.flag(data, "exact_tool_names")             # (1.14) its tools named as written: first party alone
    agent_d = data.get("agent", {})
    _known(r, agent_d, "agent.", _keys(_TOP["agent"]))
    if "offered" in agent_d and "start" in agent_d:
        r.fail("agent.start", "the older name of `agent.offered`: give one of them")
    agent = Agent(offered=r.flag(agent_d, "offered" if "offered" in agent_d else "start", "agent."),
                  name=r.string(agent_d, "name", "{app} · {folder}", "agent."))
    agents = tuple(_own_agent(r, i, x) for i, x in enumerate(r.tables(data, "agents")))   # (1.17)
    asked_d = data.get("asked", {})
    _known(r, asked_d, "asked.", _keys(_TOP["asked"]))
    asked = Asked(when=r.string(asked_d, "when", "", "asked."), pattern=r.string(asked_d, "pattern", "", "asked."),
                  otherwise=r.string(asked_d, "otherwise", "", "asked."))
    if asked.pattern:
        try:
            re.compile(asked.pattern)
        except re.error as exc:
            r.fail("asked.pattern", f"not a regular expression: {exc}")
    mark = r.string(data, "mark", "") or None
    if mark and folder is not None:
        _inside(r, folder, mark, "mark")
        if not os.path.isfile(os.path.join(folder, mark)):
            r.fail("mark", f"{mark}: no such file")
    instructions = r.string(data, "instructions", "")
    ifile = r.string(data, "instructions_file", "")
    if instructions and ifile:
        r.fail("instructions_file", "give the instructions inline or in a file, not both")
    if ifile and folder is not None:
        instructions = _read_text(r, folder, ifile, "instructions_file")

    backend = _backend(r, data.get("backend", {}))
    panel, compact, popups, slot = _panel(r, data.get("panel"), folder)
    listed = list(r.tables(data, "tools"))
    tfile = r.string(data, "tools_file", "")
    if tfile and folder is not None:                 # tools written by a build: a JSON list of [[tools]]' tables
        try:
            got = json.loads(_read_text(r, folder, tfile, "tools_file"))
        except ValueError as exc:
            r.fail("tools_file", f"{tfile}: not JSON ({exc})")
        if not isinstance(got, list) or not all(isinstance(t, dict) for t in got):
            r.fail("tools_file", f"{tfile}: a JSON list of tools, each {{name, description, input_schema, handled_by}}")
        listed += got
    tools = tuple(_tool(r, name, i, t, exact, access) for i, t in enumerate(listed))
    seen = set()
    for i, t in enumerate(tools):
        if t.name in seen:
            r.fail(f"tools[{i}].name", f"{t.name!r} twice")
        seen.add(t.name)
        if t.respond and t.handled_by == "backend" and not (backend.python or backend.command):
            r.fail(f"tools[{i}].handled_by", "\"backend\", but the app has no [backend]")
        if t.respond and t.handled_by == "panel" and panel is None:
            r.fail(f"tools[{i}].handled_by", "\"panel\", but the app has no [panel]")
    events = tuple(_event(r, name, i, e) for i, e in enumerate(r.tables(data, "events")))
    if len({e.name for e in events}) != len(events):
        r.fail("events", "an event type named twice")
    pollers = tuple(_poller(r, i, p, folder) for i, p in enumerate(r.tables(data, "pollers")))
    if len({p.name for p in pollers}) != len(pollers):
        r.fail("pollers", "a poller named twice")
    source = _context_source(r, data.get("context_source"), folder, data)
    executor = _executor(r, data)
    handles = tuple(_handles(r, i, h) for i, h in enumerate(r.tables(data, "handles")))
    if handles and panel is None:
        r.fail("handles", "an app handles intents in its panel, and it has no [panel]")
    links = tuple(_link(r, i, k) for i, k in enumerate(r.tables(data, "links")))
    if len({k.form for k in links}) != len(links):
        r.fail("links", "a form given twice")
    if links and panel is None:
        r.fail("links", "an app opens links in its panel, and it has no [panel]")
    remote_links = r.string(data, "remote_links") if "remote_links" in data else None
    remote_policies = _TOP["remote_links"]["enum"]
    if remote_links is not None and remote_links not in remote_policies:
        r.fail("remote_links", f"{remote_links!r}: one of {', '.join(remote_policies)}")
    if remote_links == "local-new" and instances != "many":
        r.fail("remote_links", 'a new instance requires instances = "many"')
    dock_actions = tuple(_dock_action(r, i, d, links, instances)
                         for i, d in enumerate(r.tables(data, "dock_actions")))
    if dock_actions and (panel is None or slot != "panel"):
        r.fail("dock_actions", "an app needs a regular [panel] to appear in the Dock")
    if len({a.label for a in dock_actions}) != len(dock_actions):
        r.fail("dock_actions", "a label given twice")
    schedules = tuple(_schedule(s, i, r.fail) for i, s in enumerate(r.tables(data, "schedules")))
    if len({s.name for s in schedules}) != len(schedules):
        r.fail("schedules", "a schedule named twice")
    if schedules and not (backend.python or backend.command):
        r.fail("schedules", "a schedule runs its backend, and the app has no [backend]")
    replaces = r.strings(data, "replaces")
    for i, gone in enumerate(replaces):
        if not NAME.match(gone) or gone == name:
            r.fail(f"replaces[{i}]", f"{gone!r}: another app's name")
    if replaces and not (backend.python or backend.command):
        r.fail("replaces", "its backend says which instances it takes over, and the app has no [backend]")
    lighthouse = r.string(data, "lighthouse", "")
    if lighthouse and not LIGHTHOUSE_VERSION.match(lighthouse):
        r.fail("lighthouse", f"{lighthouse!r}: the protocol version it needs, \"<major>.<minor>\" (\"1.0\")")
    settings = tuple(_setting(r, i, x) for i, x in enumerate(r.tables(data, "settings")))
    if len({x.name for x in settings}) != len(settings):
        r.fail("settings", "a setting named twice")
    commands, menus, badges, status = _contributed(r, data, backend)
    messages = tuple(_message(r, i, x) for i, x in enumerate(r.tables(data, "messages")))
    if len({x.kind for x in messages}) != len(messages):
        r.fail("messages", "a message's kind named twice")
    label, version = r.string(data, "label", name), r.string(data, "version", "0")
    description = r.string(data, "description", "")
    capabilities = _capabilities(r, data.get("capabilities", {}))
    for i, x in enumerate(messages):
        if x.wakes and not capabilities.message_agents:
            r.fail(f"messages[{i}].wakes", WAKES_NEED)
    return Manifest(name=name, label=label, version=version,
                    description=description, instances=instances, access=access, on_task=on_task,
                    exact_tool_names=exact, instructions=instructions, agent=agent, agents=agents, asked=asked,
                    messages=messages, mark=mark,
                    backend=backend, panel=panel, compact=compact, popups=popups, tools=tools, events=events, pollers=pollers, context_source=source, executor=executor, handles=handles,
                    links=links, dock_actions=dock_actions, remote_links=remote_links, schedules=schedules, capabilities=capabilities,
                    folder=folder, replaces=replaces, lighthouse=lighthouse, folded=r.string(data, "folded", "").strip(),
                    settings=settings, slot=slot, commands=commands, menus=menus, badges=badges, status=status)


class _Reader:
    def __init__(self, where: str):
        self.where = where

    def fail(self, key: str, why: str):
        raise ManifestError(f"{self.where}: {key}: {why}")

    def string(self, d: dict, key: str, default: Optional[str] = None, at: str = "") -> str:
        v = d.get(key, default)
        if v is None:
            self.fail(at + key, "required")
        if not isinstance(v, str):
            self.fail(at + key, f"a string, not {type(v).__name__}")
        return v

    def flag(self, d: dict, key: str, at: str = "") -> bool:
        return self.flag_default(d, key, False, at)

    def flag_default(self, d: dict, key: str, default: bool, at: str = "") -> bool:
        v = d.get(key, default)
        if not isinstance(v, bool):
            self.fail(at + key, f"true or false, not {v!r}")
        return v

    def strings(self, d: dict, key: str, at: str = "") -> Tuple[str, ...]:
        v = d.get(key, [])
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            self.fail(at + key, "a list of strings")
        return tuple(v)

    def tables(self, d: dict, key: str) -> List[dict]:
        v = d.get(key, [])
        if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
            self.fail(key, f"a list of tables ([[{key}]])")
        return v


def _known(r: _Reader, d: Any, at: str, keys: Tuple[str, ...]) -> None:
    if not isinstance(d, dict):
        r.fail(at.rstrip(".") or "the file", "a table")
    for k in d:
        if k not in keys:
            r.fail(at + k, f"not a key here (these are: {', '.join(keys)})")


def _read_text(r: _Reader, folder: str, rel: str, key: str) -> str:
    path = _inside(r, folder, rel, key)
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        r.fail(key, f"{rel}: {exc.strerror or exc}")


def _inside(r: _Reader, folder: str, rel: str, key: str) -> str:
    """`rel` as a path in the app's folder; a path that leaves it is refused."""
    if os.path.isabs(rel):
        r.fail(key, f"{rel!r}: a path in the app's folder, not an absolute one")
    path = os.path.realpath(os.path.join(folder, rel))
    if os.path.commonpath([path, os.path.realpath(folder)]) != os.path.realpath(folder):
        r.fail(key, f"{rel!r} is outside the app's folder")
    return path


def _backend(r: _Reader, d: Any) -> Backend:
    _known(r, d, "backend.", _keys(_TOP["backend"]))
    python = d.get("python")
    if python is not None:
        python = r.string(d, "python", at="backend.")
        if not re.match(_TOP["backend"]["properties"]["python"]["pattern"], python):
            r.fail("backend.python", f"{python!r}: \"module:Class\"")
    command = r.strings(d, "command", at="backend.")
    if python and command:
        r.fail("backend", "python or command, not both")
    return Backend(python=python, command=command)


def _panel(r: _Reader, d: Any, folder: Optional[str]) -> Tuple[Optional[str], bool, Tuple[str, ...], str]:
    """[panel]: its entry page; whether it draws a small form of its own when minimized (`compact`, 1.3); the popups it
    opens (`popups`, 1.3: names, each its entry's own page in a frame of its own); where it draws (`slot`, 1.4)."""
    if d is None:
        return None, False, (), "panel"
    _known(r, d, "panel.", _keys(_TOP["panel"]))
    entry = r.string(d, "entry", at="panel.")
    if folder is not None:
        path = _inside(r, folder, entry, "panel.entry")
        if not os.path.isfile(path):
            r.fail("panel.entry", f"{entry}: no such file in the app's folder")
    popups = r.strings(d, "popups", at="panel.")
    for i, name in enumerate(popups):
        if not PART.match(name):
            r.fail(f"panel.popups[{i}]", f"{name!r}: lowercase letters, digits and _, starting with a letter")
    if len(set(popups)) != len(popups):
        r.fail("panel.popups", "a popup named twice")
    slot = r.string(d, "slot", "panel", at="panel.")
    if slot not in SLOTS:
        r.fail("panel.slot", f"{slot!r}: one of {', '.join(SLOTS)}")
    return entry, r.flag(d, "compact", at="panel."), popups, slot


def _tool(r: _Reader, app: str, i: int, d: dict, exact: bool = False, access: str = "task") -> Tool:
    at = f"tools[{i}]."
    _known(r, d, at, _keys(_DEFS["tool"]))
    name = r.string(d, "name", at=at)
    if not PART.match(name):
        r.fail(at + "name", f"{name!r}: lowercase letters, digits and _, starting with a letter")
    seen_as = name if exact else tool_name(app, name)     # (1.14: an app's whose tools are named as written)
    if len(seen_as) > TOOL_NAME_MAX:
        r.fail(at + "name", f"{seen_as!r} is longer than {TOOL_NAME_MAX}")
    schema = d.get("input_schema", {"type": "object", "properties": {}})
    if not isinstance(schema, dict) or schema.get("type") != "object":
        r.fail(at + "input_schema", "a JSON Schema whose type is \"object\"")
    if INSTANCE_ARG in (schema.get("properties") or {}) and access != ALL:   # (1.14: one instance, nothing to choose)
        r.fail(at + "input_schema", f"{INSTANCE_ARG!r} is the host's argument: which instance, for an agent attached "
                                    "to more than one")
    handled_by = r.string(d, "handled_by", "backend", at=at)
    if handled_by not in HANDLED_BY:
        r.fail(at + "handled_by", f"{handled_by!r}: one of {', '.join(HANDLED_BY)}")
    respond = r.flag_default(d, "respond", True, at=at)
    reply = r.string(d, "reply", DEFAULT_REPLY, at=at)
    if respond and "reply" in d:
        r.fail(at + "reply", "a tool's reply is the platform's, for a tool with no response (respond = false)")
    waits = r.string(d, "waits", at=at) if "waits" in d else None     # (1.15) its argument saying how long
    if waits is not None:
        arg = (schema.get("properties") or {}).get(waits)
        if not isinstance(arg, dict) or arg.get("type") not in ("number", "integer"):
            r.fail(at + "waits",
                   f"{waits!r}: a number argument of its input_schema, which says how many seconds it may wait")
        if not respond:
            r.fail(at + "waits", "a tool with no response waits for nothing")
    return Tool(name=name, description=r.string(d, "description", at=at), input_schema=schema, handled_by=handled_by,
                respond=respond, reply=reply, waits=waits)


def _event(r: _Reader, app: str, i: int, d: dict) -> EventDef:
    """An [[events]] table: each property a name (optional, describing) or a table {name, required, identifies}, as
    ag's Property says them. `description` is for the reader of the manifest."""
    at = f"events[{i}]."
    _known(r, d, at, _keys(_DEFS["event"]))
    name = r.string(d, "name", at=at)
    prefix = app + "."
    if not name.startswith(prefix) or not PART.match(name[len(prefix):]):
        r.fail(at + "name", f"{name!r}: \"{prefix}<what>\", <what> lowercase letters, digits and _")
    r.string(d, "description", "", at=at)
    raw = d.get("properties", [])
    if not isinstance(raw, list):
        r.fail(at + "properties", "a list of names or {name, required, identifies} tables")
    props = []
    for j, p in enumerate(raw):
        where = f"{at}properties[{j}]."
        if isinstance(p, str):
            p = {"name": p}
        if not isinstance(p, dict):
            r.fail(at + "properties", "a list of names or {name, required, identifies} tables")
        _known(r, p, where, _keys(_DEFS["event"]["properties"]["properties"]["items"]["oneOf"][1]))
        pname = r.string(p, "name", at=where)
        if not PROPERTY_NAME.match(pname):
            r.fail(where + "name", f"{pname!r}: letters, digits and _, not starting with a digit")
        if pname in HOST_PROPERTY_NAMES:
            r.fail(where + "name", f"{pname!r} is the host's: every app event carries it")
        props.append(PropertyDef(pname, required=r.flag(p, "required", where),
                                 identifies=r.flag(p, "identifies", where)))
    if len({p.name for p in props}) != len(props):
        r.fail(at + "properties", "a property named twice")
    return EventDef(name, tuple(props))


def _poller(r: _Reader, i: int, d: dict, folder: Optional[str]) -> PollerDef:
    at = f"pollers[{i}]."
    _known(r, d, at, _keys(_DEFS["poller"]))
    name = r.string(d, "name", at=at)
    if not PART.match(name):
        r.fail(at + "name", f"{name!r}: lowercase letters, digits and _, starting with a letter")
    cls = r.string(d, "class", at=at)
    file = d.get("file")
    if file is not None:
        file = r.string(d, "file", at=at)
        if not re.match(_DEFS["poller"]["then"]["properties"]["class"]["pattern"], cls):
            r.fail(at + "class", f"{cls!r}: the class's name in {file}")
        if folder is not None and not os.path.isfile(_inside(r, folder, file, at + "file")):
            r.fail(at + "file", f"{file}: no such file in the app's folder")
    elif not re.match(_DEFS["poller"]["else"]["properties"]["class"]["pattern"], cls):
        r.fail(at + "class", f"{cls!r}: \"module:Class\", or a class's name with `file`")
    args = d.get("args", {})
    if not isinstance(args, dict):
        r.fail(at + "args", "a table")
    return PollerDef(name=name, cls=cls, file=file, args=dict(args))


def _context_source(r: _Reader, d: Any, folder: Optional[str], data: dict) -> Optional[ContextSourceDef]:
    """[context_source] (1.5): its keys, and what it asks against the capabilities the app asks."""
    if d is None:
        return None
    at = "context_source."
    if not isinstance(d, dict):
        r.fail("context_source", "a table")
    _known(r, d, at, _keys(_DEFS["context_source"]))
    entry = r.string(d, "entry", at=at)
    if not re.match(_DEFS["context_source"]["properties"]["entry"]["pattern"], entry):
        r.fail(at + "entry", f"{entry!r}: \"module:Class\", a ContextSource in the app's folder")
    if folder is not None:
        module = entry.split(":")[0].replace(".", os.sep)
        if not any(os.path.isfile(os.path.join(folder, module + x)) for x in (".py", os.sep + "__init__.py")):
            r.fail(at + "entry", f"{entry}: no module {entry.split(':')[0]} in the app's folder")
    outputs, watches = r.strings(d, "outputs", at=at), r.strings(d, "watches", at=at)
    caps = data.get("capabilities") if isinstance(data.get("capabilities"), dict) else {}
    texts = bool(d.get("texts", False))
    if outputs and not caps.get("context"):
        r.fail(at + "outputs", "events put in agents' context: the app asks the `context` capability")
    if texts and not caps.get("transcript"):
        r.fail(at + "texts", "the conversation's texts: the app asks the `transcript` capability")
    reads = caps.get("reads") if isinstance(caps.get("reads"), list) else []
    for i, t in enumerate(watches):
        if t not in reads:
            r.fail(f"{at}watches[{i}]", f"{t!r}: a type its `reads` capability names")
    default = d.get("default", "off")
    if default not in ("on", "off"):
        r.fail(at + "default", f"{default!r}: \"on\" or \"off\"")
    for key in ("before_call", "texts"):
        if key in d and not isinstance(d[key], bool):
            r.fail(at + key, "true or false")
    return ContextSourceDef(entry=entry, outputs=outputs, before_call=bool(d.get("before_call", True)), texts=texts,
                            watches=watches, default=default)


def _executor(r: _Reader, data: dict) -> bool:
    """[executor] (1.6): a table of no keys, the role alone; absent, none."""
    if "executor" not in data:
        return False
    d = data["executor"]
    if not isinstance(d, dict):
        r.fail("executor", "a table (the role alone: no keys)")
    _known(r, d, "executor.", _keys(_TOP["executor"]))
    return True


def _handles(r: _Reader, i: int, d: dict) -> Handles:
    at = f"handles[{i}]."
    _known(r, d, at, _keys(_DEFS["handles"]))
    intent = r.string(d, "intent", at=at)
    if intent not in INTENTS:
        r.fail(at + "intent", f"{intent!r}: one of {', '.join(INTENTS)}")
    types = r.strings(d, "types", at=at)
    if types and intent != "open-file":
        r.fail(at + "types", "media types are for open-file only")
    for t in types:
        if not re.match(_DEFS["handles"]["properties"]["types"]["items"]["pattern"], t):
            r.fail(at + "types", f"{t!r}: a media type such as \"application/pdf\" or \"image/*\"")
    return Handles(intent=intent, types=types)


def _setting(r: _Reader, i: int, d: dict) -> Setting:
    at = f"settings[{i}]."
    _known(r, d, at, _keys(_DEFS["setting"]))
    name = r.string(d, "name", at=at)
    if not PART.match(name):
        r.fail(at + "name", f"{name!r}: lowercase letters, digits and _, starting with a letter")
    kind = r.string(d, "type", "string", at)
    if kind not in SETTING_TYPES:
        r.fail(at + "type", f"{kind!r}: one of {', '.join(SETTING_TYPES)}")
    choices = r.strings(d, "choices", at)
    if kind == "choice" and not choices:
        r.fail(at + "choices", "a choice's values, at least one")
    if kind != "choice" and choices:
        r.fail(at + "choices", f"only a setting of type \"choice\" has them, not {kind!r}")
    from_config = r.string(d, "from_config", "", at)
    if from_config and not CONFIG_KEY.match(from_config):
        r.fail(at + "from_config", f"{from_config!r}: a key of the home's config.toml, \"<section>.<key>\"")
    made = Setting(name=name, label=r.string(d, "label", name, at), type=kind,
                   description=r.string(d, "description", "", at), choices=choices, from_config=from_config)
    default = d.get("default")
    if default is None:
        default = {"boolean": False, "choice": choices[0] if choices else None}.get(kind, "")
    try:
        default = setting_value(made, default)
    except ValueError as exc:
        r.fail(at + "default", str(exc).split(": ", 1)[-1])
    return Setting(**{**made.__dict__, "default": default})


def _icon(r: _Reader, d: dict, at: str) -> str:
    icon = r.string(d, "icon", "", at)
    if icon and not ICON.match(icon):
        r.fail(at + "icon", f"{icon!r}: one of Lighthouse's icons, by name (lowercase letters, digits and -)")
    return icon


def _title(r: _Reader, d: dict, at: str) -> str:
    title = r.string(d, "title", at=at).strip()
    if not title or len(title) > 80:
        r.fail(at + "title", "what the user reads it as: 1 to 80 characters")
    return title


def _named(r: _Reader, d: dict, at: str) -> str:
    name = r.string(d, "name", at=at)
    if not PART.match(name):
        r.fail(at + "name", f"{name!r}: lowercase letters, digits and _, starting with a letter")
    return name


def _own_agent(r: "_Reader", i: int, d: dict) -> OwnAgentDef:
    """(1.17) One of its [[agents]]: its name, a template of {app} and {folder}."""
    at = f"agents[{i}]."
    _known(r, d, at, _keys(_DEFS["own_agent"]))
    return OwnAgentDef(name=r.string(d, "name", "{app} · {folder}", at))


def _message(r: "_Reader", i: int, d: dict) -> Message:
    """(1.10) One of its [[messages]]: its kind a name, its shape one Chat draws, its line short, its link an ag:// one."""
    at = f"messages[{i}]."
    _known(r, d, at, _keys(_DEFS["message"]))
    kind = r.string(d, "kind", at=at)
    if not PART.match(kind):
        r.fail(at + "kind", f"{kind!r}: lowercase letters, digits and _, starting with a letter")
    shapes = tuple(_DEFS["message"]["properties"]["shape"]["enum"])
    shape = r.string(d, "shape", at=at)
    if shape not in shapes:
        r.fail(at + "shape", f"{shape!r}: one of {', '.join(shapes)}")
    line = r.string(d, "line", "", at)
    if len(line) > _DEFS["message"]["properties"]["line"]["maxLength"]:
        r.fail(at + "line", "at most 200 characters")
    link = r.string(d, "open", "", at)
    if link and not link.startswith("ag://"):
        r.fail(at + "open", f"{link!r}: an ag:// link")
    by_user = r.flag(d, "by_user", at)
    if shape == "yours" and not by_user:
        r.fail(at + "by_user", "a yours message carries the user's own words: true")
    wakes = r.flag(d, "wakes", at)
    classes = {}                        # (1.16) what the group's other agents are shown of it; what its agent keeps
    for key in ("shared", "kept"):
        if key not in d:
            continue
        value = r.string(d, key, at=at)
        allowed = tuple(_DEFS["message"]["properties"][key]["enum"])
        if value not in allowed:
            r.fail(at + key, f"{value!r}: one of {', '.join(allowed)}")
        if by_user:
            r.fail(at + key, OWN_WORDS_WHOLE)
        classes[key] = value
    return Message(kind=kind, shape=shape, line=line, open=link, by_user=by_user, wakes=wakes, **classes)


def _contributed(r: _Reader, data: dict, backend: Backend) -> Tuple[Tuple[Command, ...], Tuple[Menu, ...],
                                                                     Tuple[Badge, ...], Tuple[StatusItem, ...]]:
    """(1.4) Its [[commands]], [[menus]], [[badges]] and [[status]]: each named once; a menu's command, and a status
    item's, one of its commands, a menu at a contribution point, its `when` of that point's facts; a command run by its
    backend, so it has one."""
    commands = []
    for i, d in enumerate(r.tables(data, "commands")):
        at = f"commands[{i}]."
        _known(r, d, at, _keys(_DEFS["command"]))
        commands.append(Command(_named(r, d, at), _title(r, d, at), _icon(r, d, at), r.flag_default(d, "palette", True,
                                                                                                    at)))
    if len({c.name for c in commands}) != len(commands):
        r.fail("commands", "a command named twice")
    if commands and not (backend.python or backend.command):
        r.fail("commands", "a command runs in its backend (commands.handle), and the app has no [backend]")
    names = {c.name for c in commands}
    menus = []
    for i, d in enumerate(r.tables(data, "menus")):
        at = f"menus[{i}]."
        _known(r, d, at, _keys(_DEFS["menu"]))
        command = r.string(d, "command", at=at)
        if command not in names:
            r.fail(at + "command", f"{command!r}: one of its [[commands]]")
        on = r.string(d, "on", at=at)
        if on not in _contributions.MENU_POINTS:
            r.fail(at + "on", f"{on!r}: one of Lighthouse's contribution points ({', '.join(_contributions.MENU_POINTS)})")
        when = r.string(d, "when", "", at)
        why = _contributions.when_refusal(when, on)
        if why:
            r.fail(at + "when", why)
        menus.append(Menu(command, on, when.strip()))
    if len({(m.command, m.on) for m in menus}) != len(menus):
        r.fail("menus", "a command offered twice at the same point")
    badges = []
    for i, d in enumerate(r.tables(data, "badges")):
        at = f"badges[{i}]."
        _known(r, d, at, _keys(_DEFS["badge"]))
        badges.append(Badge(_named(r, d, at), _title(r, d, at), _icon(r, d, at)))
    if len({b.name for b in badges}) != len(badges):
        r.fail("badges", "a badge named twice")
    status = []
    for i, d in enumerate(r.tables(data, "status")):
        at = f"status[{i}]."
        _known(r, d, at, _keys(_DEFS["status_item"]))
        command = r.string(d, "command", "", at)
        if command and command not in names:
            r.fail(at + "command", f"{command!r}: one of its [[commands]]")
        status.append(StatusItem(_named(r, d, at), _title(r, d, at), _icon(r, d, at), command))
    if len({x.name for x in status}) != len(status):
        r.fail("status", "a status item named twice")
    return tuple(commands), tuple(menus), tuple(badges), tuple(status)


def _link(r: _Reader, i: int, d: dict) -> "_links.Link":
    at = f"links[{i}]."
    _known(r, d, at, _keys(_DEFS["link"]))
    try:
        return _links.form(r.string(d, "form", at=at), r.string(d, "about", "", at=at).strip(),
                           r.flag(d, "paths", at))
    except ValueError as exc:
        r.fail(at + "form", str(exc))


def _dock_action(r: _Reader, i: int, d: dict, links: Tuple["_links.Link", ...], instances: str) -> DockAction:
    at = f"dock_actions[{i}]."
    schema = _DEFS["dock_action"]
    _known(r, d, at, _keys(schema))
    label = r.string(d, "label", at=at).strip()
    if not label:
        r.fail(at + "label", "a menu label is required")
    path = r.string(d, "path", "", at)
    if path and (path.startswith("/") or "?" in path or "#" in path or
                 not any(link.match(path) is not None for link in links)):
        r.fail(at + "path", "a path matching one of the app's [[links]]")
    new = r.flag(d, "new", at)
    if new and instances != "many":
        r.fail(at + "new", 'a new instance requires instances = "many"')
    where = r.string(d, "where", "tab", at)
    if where not in schema["properties"]["where"]["enum"]:
        r.fail(at + "where", 'expected "tab" or "window"')
    return DockAction(label, path, new, where)


def _capabilities(r: _Reader, d: Any) -> Capabilities:
    _known(r, d, "capabilities.", (*CAPABILITIES, *CAPABILITY_NAMES))
    if any(k in d for k in CAPABILITY_NAMES):                 # (1.24) its name now: read as the key it has had
        d = dict(d)
        for now, before in CAPABILITY_NAMES.items():
            if now in d:
                if before in d and d[before] != d[now]:
                    r.fail(f"capabilities.{now}", f"the name now of `{before}`, given too and otherwise: give one")
                d[before] = d.pop(now)
    reads = r.strings(d, "reads", at="capabilities.")
    uses = r.strings(d, "uses", at="capabilities.")
    for i, name in enumerate(uses):
        if not NAME.match(name):
            r.fail(f"capabilities.uses[{i}]", f"{name!r}: an app's name")
    return Capabilities(native_view=r.flag(d, "native_view", "capabilities."), reads=reads, uses=uses,
                        files=r.flag(d, "files", "capabilities."), commands=r.flag(d, "commands", "capabilities."),
                        message_agents=r.flag(d, "message_agents", "capabilities."),
                        transcript=r.flag(d, "transcript", "capabilities."),
                        edit_guard=r.flag(d, "edit_guard", "capabilities."),
                        docs=r.flag(d, "docs", "capabilities."), actors=r.flag(d, "actors", "capabilities."),
                        notify=r.flag(d, "notify", "capabilities."),
                        message_actors=r.flag(d, "message_actors", "capabilities."),
                        context=r.flag(d, "context", "capabilities."),
                        **{k: r.flag(d, k, "capabilities.") for k in NEWER_FLAGS},
                        chat=r.flag(d, "chat", "capabilities."),
                        **{k: r.flag(d, k, "capabilities.") for k in SYSTEM_TIER_LATER},
                        contributions=r.flag(d, "contributions", "capabilities."))


__all__ = ["FILE", "NAME", "PART", "PROPERTY_NAME", "LIGHTHOUSE_VERSION", "TOOL_NAME_MAX", "INSTANCE_ARG", "INSTANCES",
           "ACCESS", "ALL", "NO_TASK", "OFFERS", "ON_TASK", "RESERVED", "HANDLED_BY", "DEFAULT_REPLY", "HOST_PROPERTIES", "HOST_PROPERTY_NAMES",
           "CONTEXT_TYPES", "EXECUTOR_TYPES", "NEWER_FLAGS", "HOST_RECORDS", "NOTICE_TYPES", "SHOWS", "NOTICE_TITLE_CHARS", "NOTICE_TEXT_CHARS",
           "NOTICE_KEY_CHARS", "NOTICE_WHERE_BYTES", "INTENTS", "CAPABILITIES", "CAPABILITY_NAMES", "NAME_NOW", "ManifestError", "PropertyDef",
           "EventDef", "Tool", "Handles", "PollerDef", "Backend", "Capabilities", "Asked", "Message", "Agent", "Manifest",
           "Setting", "SETTING_TYPES", "setting_value", "on_task_default", "too_new", "TooNew", "tool_name", "split_tool_name",
           "load", "parse", "SCHEMA", "SLOTS", "SYSTEM_SLOTS", "ICON", "BADGE_CHARS", "STATUS_CHARS", "TIP_CHARS",
           "Command", "Menu", "Badge", "StatusItem"]
