"""The `lighthouse` object, defined once: every call an app makes of Lighthouse, every handler Lighthouse calls of an app, and
what each takes and answers -- written as data, data/definition.json (its format: data/definition.schema.json and
README.md, "The definition"), which this module loads, as any other language reads it. The app library carries the
calls over the app's stdin and stdout (protocol.py); the panel kit over its own connection. Both use these names; the
server checks each call's capability, the same whichever way it came (capabilities.py). Standard library only.

    PROTOCOL            (major, minor): within a major only additions -- a call, an optional parameter, a handler,
                        a key of an answer -- each minor recorded as it was released (tests/lighthouse_schema/<it>.json)
    ADDED               {(major, minor): what it added, in words}
    CALLS               {name: Call}: what an app asks of Lighthouse, "<part>.<what>": the public contract
    HANDLERS            {name: Handler}: what Lighthouse asks of an app, which it registers on the object
    SYSTEM              {name: Call}: the system tier -- what only Lighthouse's own apps (first party) call, versioned with
                        Lighthouse itself, no promise kept to any other; SYSTEM_CAPABILITIES theirs
    UNBOUND             the calls a backend makes bound to no instance: the app's own (instances.list, data.folder, ...)
    ERRORS              {kind: {status, since, doc}}: the kinds of a call's failure (errors.py's classes)
    call(name, system)  the definition a call is made by: the system tier's for a first party app asking its capability
    schema()            the public contract as JSON Schema, for generated clients and the per-version schema test;
                        system_schema() the system tier's
    DEFINITION          the data itself, as definition.json has it

A call's `where`:

    both       the backend (`lighthouse.at(instance)`) and the panel (bound to its instance)
    backend    only the backend: what needs no screen and is the app's own (its folder, its panels, the desktop link)
    panel      only the panel: what acts on the page in front of the user (`lighthouse.ui`)

Parameters are JSON types: "string", "integer", "number", "boolean", "object", "array", "any", and "bytes" (carried
raw after the message, never as base64); a name ending in "?" is optional. An instance is implied: the backend's
`at(instance)` and the panel's binding add it. `stream`: answered by a stream of items, until either side ends it.

The system tier (SYSTEM): what Lighthouse's own apps -- first party: shipped with it, in its repository's apps/
(capabilities.py's first_party) -- may call besides the contract, free to change in any commit, since their only callers
are built and tested in this repository. Never in the public schema (`schema`, what tests/lighthouse_schema/ records) nor
the public calls (lighthouse_app's calls.py, the panel kit's lighthouse.d.ts): lighthouse_app.system and the kit's
lighthouse.system have them. A system call is refused to any app not first party, whatever its manifest asks, and needs
the system capability it names; installing refuses a manifest asking one unless it is first party. A system call named
as a public one is that call as a first party app asking its capability makes it -- its own parameters, its reach -- the
public one's among them: Chat's agents.send is the user's own message, with its send's id, to any agent of the home.

Agent branches were removed: docs.branches, docs.approve and docs.decide stay, as a 1.x keeps every call, and go at the
next major -- docs.branches answers [], approve and decide refuse (no actor works on a branch). Their `doc` stays the
recorded 1.2's, which the current version must equal (tests/test_lighthouse_versions.py)."""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional, Tuple

from . import read_data

#: The definition, as data/definition.json has it.
DEFINITION: Dict[str, Any] = read_data("definition.json")
_FORMAT: Dict[str, Any] = read_data("definition.schema.json")["$defs"]


def _version(text: str) -> Tuple[int, int]:
    major, minor = text.split(".")
    return int(major), int(minor)


PROTOCOL: Tuple[int, int] = _version(DEFINITION["protocol"])
#: What each minor added, for an app that needs it to say so (its manifest's `lighthouse`).
ADDED: Dict[Tuple[int, int], str] = {_version(k): v for k, v in DEFINITION["added"].items()}

BOTH, BACKEND, PANEL = "both", "backend", "panel"
#: The media type of a request's answer that is a stream of frames (1.2: lighthouse_app's Response.stream, the panel kit's
#: lighthouse.stream): each frame a head (JSON) and data (bytes, or none), framed as frames.py says.
FRAMES: str = DEFINITION["frames"]
WHERE: Tuple[str, ...] = tuple(_FORMAT["where"]["enum"])
TYPES: Tuple[str, ...] = tuple(_FORMAT["type"]["enum"])


@dataclass(frozen=True)
class Call:
    name: str                                   # "<part>.<what>": agents.send
    where: str                                  # BOTH | BACKEND | PANEL
    params: Dict[str, str] = field(default_factory=dict)    # name ("?" optional) -> type
    returns: str = "null"
    capability: Optional[str] = None            # the manifest's [capabilities] key it needs, if any
    stream: bool = False                        # answered by a stream of items
    doc: str = ""
    since: str = ""                             # the version it came in ("": the system tier's, versioned with Lighthouse)
    params_since: Dict[str, str] = field(default_factory=dict)   # a parameter added later: the version it came in
    unbound: bool = False                       # the app's own: its backend makes it bound to no instance


@dataclass(frozen=True)
class Handler:
    name: str                                   # what the app registers: tools.handle("add", fn) -> "tool"
    params: Dict[str, str] = field(default_factory=dict)
    returns: str = "null"
    where: str = BACKEND                        # who answers it: the backend, the panel (a panel's own tools), or
                                                # both (each is told: settings_changed)
    stream: bool = False
    doc: str = ""
    since: str = ""
    params_since: Dict[str, str] = field(default_factory=dict)


def _call(name: str, d: Dict[str, Any]) -> Call:
    return Call(name, d["where"], dict(d["params"]), d["returns"], d["capability"], d["stream"], d["doc"],
                d.get("since", ""), dict(d.get("params_since") or {}), bool(d.get("unbound")))


def _handler(name: str, d: Dict[str, Any]) -> Handler:
    return Handler(name, dict(d["params"]), d["returns"], d["where"], d["stream"], d["doc"], d.get("since", ""),
                   dict(d.get("params_since") or {}))


CALLS: Dict[str, Call] = {n: _call(n, d) for n, d in DEFINITION["calls"].items()}
#: The system tier's capabilities, a first party app's alone: `chat`, an agent's pane (Chat and its views).
SYSTEM_CAPABILITIES: Tuple[str, ...] = tuple(DEFINITION["system_capabilities"])
SYSTEM: Dict[str, Call] = {n: _call(n, d) for n, d in DEFINITION["system"].items()}
HANDLERS: Dict[str, Handler] = {n: _handler(n, d) for n, d in DEFINITION["handlers"].items()}
#: The calls of the unbound object: what is the app's, not one instance's.
UNBOUND: Tuple[str, ...] = tuple(n for n, c in CALLS.items() if c.unbound)
#: The kinds of a call's failure: each the HTTP status a panel's request failing so is answered with, its version.
ERRORS: Dict[str, Dict[str, Any]] = DEFINITION["errors"]


def check() -> None:
    """Every call and handler well formed -- what data/definition.schema.json says, and what no schema can: a known
    `where` and types, a name of two parts for a call; a version no later than the protocol's, a parameter's no earlier
    than its call's; each system call needing a system capability, and one named as a public call taking that call's
    parameters, the same way, and answering the same way. ValueError."""
    for c in (*CALLS.values(), *SYSTEM.values()):
        part, _, what = c.name.partition(".")
        if not part or not what or c.where not in WHERE:
            raise ValueError(f"call {c.name!r}: a name '<part>.<what>' and a where of {WHERE}")
    for name, kind in [(f"{x.name}.{p}", t) for x in (*CALLS.values(), *SYSTEM.values(), *HANDLERS.values())
                       for p, t in x.params.items()]:
        if kind not in TYPES:
            raise ValueError(f"{name}: type {kind!r} is none of {TYPES}")
    for c in CALLS.values():
        if c.capability in SYSTEM_CAPABILITIES:
            raise ValueError(f"call {c.name}: a system capability ({c.capability}) is the system tier's alone")
    for c in SYSTEM.values():
        if c.capability not in SYSTEM_CAPABILITIES:
            raise ValueError(f"system call {c.name}: its capability one of {SYSTEM_CAPABILITIES}")
        public = CALLS.get(c.name)
        if public is not None and (not set(public.params.items()) <= set(c.params.items())
                                   or (public.where, public.stream) != (c.where, c.stream)):
            raise ValueError(f"system call {c.name}: the public call's parameters among its own, its where and stream")
        if c.since or c.params_since or c.unbound:
            raise ValueError(f"system call {c.name}: versioned with Lighthouse, no `since`; never unbound")
    for x in (*CALLS.values(), *HANDLERS.values()):
        if not x.since or _version(x.since) > PROTOCOL:
            raise ValueError(f"{x.name}: since {x.since!r}, a version no later than {PROTOCOL}")
        for p, v in x.params_since.items():
            if p not in [q.rstrip("?") for q in x.params] or not _version(x.since) < _version(v) <= PROTOCOL:
                raise ValueError(f"{x.name}({p}): since {v!r}, after its call's and no later than {PROTOCOL}")
    for c in CALLS.values():
        if c.unbound and c.where == PANEL:
            raise ValueError(f"call {c.name}: unbound, so the backend's")


def call(name: str, system: bool = False) -> Optional[Call]:
    """The definition of call `name` a caller makes: the system tier's, for a first party app asking its capability
    (`system`), where it has one; else the public one, if any."""
    return (SYSTEM.get(name) if system else None) or CALLS.get(name)


def _type(kind: str) -> dict:
    if kind == "any":
        return {}
    if kind == "bytes":
        return {"type": "string", "contentEncoding": "raw"}
    return {"type": kind}


def _params(given: Dict[str, str]) -> dict:
    names = {p.rstrip("?"): p for p in given}
    return {"type": "object", "properties": {n: _type(given[p]) for n, p in names.items()},
            "required": [n for n, p in names.items() if not p.endswith("?")], "additionalProperties": False}


def _calls_schema(calls: Dict[str, Call]) -> dict:
    return {c.name: {"where": c.where, "params": _params(c.params), "returns": _type(c.returns),
                     "capability": c.capability, "stream": c.stream, "doc": c.doc} for c in calls.values()}


def schema() -> dict:
    """The public calls and handlers as JSON Schema: what generated clients and the per-version schema test read. The
    system tier is not in it (`system_schema`)."""
    return {
        "protocol": "%d.%d" % PROTOCOL,
        "calls": _calls_schema(CALLS),
        "handlers": {h.name: {"where": h.where, "params": _params(h.params), "returns": _type(h.returns),
                              "stream": h.stream, "doc": h.doc} for h in HANDLERS.values()},
    }


def system_schema() -> dict:
    """The system tier's calls as JSON Schema, for what is generated for Lighthouse's own apps alone (lighthouse_app/system.py,
    the panel kit's lighthouse-system.d.ts): no version of its own, no promise kept."""
    return {"tier": "system", "capabilities": list(SYSTEM_CAPABILITIES), "calls": _calls_schema(SYSTEM)}


check()
__all__ = ["PROTOCOL", "ADDED", "CALLS", "SYSTEM", "SYSTEM_CAPABILITIES", "HANDLERS", "UNBOUND", "Call", "Handler",
           "call", "schema", "system_schema", "BOTH", "BACKEND", "PANEL", "FRAMES", "WHERE", "TYPES", "DEFINITION",
           "ERRORS", "asdict"]
