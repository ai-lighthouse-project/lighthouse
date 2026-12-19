"""What an app may call, by its manifest's capabilities: checked on every call of the `lighthouse` object, whichever way it
came -- the backend's over its connection, the panel's over postMessage -- by the platform (its
application_layer/server/apps/capabilities.py calls `check` with what it knows of the instance), and by the fake
Lighthouse apps are tested against (testing.py), so a test refuses what the platform would.

    check(manifest, call, args, attached=(), side="backend", first_party=False)
                                       raises why the call is refused; None: it may

What each needs, beyond its arguments being those definition.py declares (Invalid) and its `where` (a panel's call is
the panel's alone, a backend's the backend's: Refused):

    agents.send, answer, interrupt     to an agent attached to the instance: message_agents (or message_actors,
                                       which reaches any actor of the group); to any other: message_actors
    agents.start                       message_agents; with attach=False (an actor of the group, not its own):
                                       message_actors
    agents.list, agents.states         all=True (the group's every actor): actors
    agents.state                       of an agent not attached: actors
    agents.transcript                  transcript, of an agent attached to it
    agents.close (1.19)                message_agents, of an agent attached to it (the platform closes only the
                                       instance's own: agents.list's `own`)
    apps.use, apps.call (1.32)         `app` one its capabilities.uses names -- never itself: its own tools are its
                                       own to run (the platform checks the instance called is of its group)
    events.read, events.subscribe      types it may read (Manifest.may_read): its own, the context types, the host's
                                       records of it; any other (another app's, the agents' own) named in `reads`
    events.insert                      types it may insert (Manifest.may_insert): its own, and the context types --
                                       which put what it says in its agents' context: `context` (1.2); an
                                       executor's (1.6, [executor]) `file_touched` too, with `context`
    badges.set (1.4)                   a badge its manifest declares ([[badges]]), on an agent attached to the
                                       instance -- or, the app asking `actors`, any agent of its group (the server
                                       checks the group); its value and tip no longer than the manifest's limits
    status.set (1.4)                   an item its manifest declares ([[status]]); its text and tip as long at most
    the rest                           the capability definition.py names, if any: notices.* notify, docs.* docs,
                                       ui.show message_actors, ui.native_* native_view
    the system tier's (definition.py's SYSTEM)   only for an app that comes with Lighthouse -- first party, as the caller
                                       says (`first_party`) -- whatever its manifest asks, and asking the system
                                       capability the call names (`chat`). A system call named as a public one (Chat's
                                       agents.send, answer, interrupt, state, transcript: of any agent of the home) is
                                       made as the system tier says by such an app, as the public one by any other --
                                       which is refused the system one's own arguments

Which apps are first party, decided here alone:

    first_party(manifest, shipped=())  whether the app was read from a folder of its own in one of `shipped` --
                                       where Lighthouse keeps the apps it ships, which the server names (the installer's
                                       finding.SHIPPED: the repository's apps/) -- or, for tests only, in one of
                                       those LIGHTHOUSE_FIRST_PARTY_APPS names
    first_party_refusal(manifest, shipped=())   why an app may not be installed, run or answered as it asks: a
                                       system capability (FIRST_PARTY_ONLY), or a slot of the screen's own (its
                                       [panel] slot, 1.4: manifest.SYSTEM_SLOTS), asked by one that is not; None
    install_refusal(manifest, first_party)      the same, the app first party or not as the caller found it

And what it may serve from disk, a request answered with a file (Response.file_at):

    served_file(manifest, named, folders)    the file's real path, if it is one the app may serve; Refused, NotFound

The rules are written here, in code; vectors/capabilities.json pins them, case by case, for this check and any other
implementation's (README.md, "Capabilities"). Standard library only."""

import os
from typing import Any, Collection, Dict, Iterable, Optional

from . import definition
from .errors import Invalid, NotFound, Refused
from .manifest import ALL, BADGE_CHARS, CONTEXT_TYPES, EXECUTOR_TYPES, STATUS_CHARS, SYSTEM_SLOTS, TIP_CHARS

_JSON = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list, tuple),
    "bytes": (bytes, bytearray, memoryview),
    "null": (type(None),),
}
#: The arguments the way a call came adds, not the call's own: the instance it is bound to.
CARRIED = ("instance",)
#: The capabilities only a first party app may ask, one shipped with Lighthouse (`first_party`): the system tier's.
FIRST_PARTY_ONLY = definition.SYSTEM_CAPABILITIES
#: Folders (os.pathsep apart) whose apps are first party besides those Lighthouse ships: for tests, never for an app.
FIRST_PARTY_ENV = "LIGHTHOUSE_FIRST_PARTY_APPS"


def _has(manifest: Any, capability: str) -> bool:
    return bool(getattr(manifest.capabilities, capability, False))


def _asks(manifest: Any, capability: str) -> str:
    from .manifest import CAPABILITIES, NAME_NOW           # (a name's words for the user; the name an app gives now)
    what = CAPABILITIES.get(capability, capability)
    return f"{manifest.label} does not ask for {what} (capabilities.{NAME_NOW.get(capability, capability)})"


def first_party(manifest: Any, shipped: Iterable[str] = ()) -> bool:
    """Whether app `manifest` is first party: read from a folder of its own directly in one of `shipped` -- where
    Lighthouse keeps the apps it ships, as the platform names it -- or in one LIGHTHOUSE_FIRST_PARTY_APPS names (tests). An
    app parsed from no folder, or installed (in <home>/apps), or found on LIGHTHOUSE_APPS_PATH elsewhere, is not."""
    folder = getattr(manifest, "folder", None)
    if not folder:
        return False
    parent = os.path.dirname(os.path.realpath(folder))
    roots = [*shipped, *[p for p in os.environ.get(FIRST_PARTY_ENV, "").split(os.pathsep) if p]]
    return any(parent == os.path.realpath(r) for r in roots if r)


def _system_slot(manifest: Any) -> Optional[str]:
    slot = getattr(manifest, "slot", "panel")
    return slot if slot in SYSTEM_SLOTS else None


def _first_party_only(manifest: Any) -> str:
    asked = [f"capabilities.{c}" for c in FIRST_PARTY_ONLY if _has(manifest, c)]
    slot = _system_slot(manifest)
    if slot:
        asked.append(f"the screen's {slot} slot ([panel] slot)")
    if _for_every_agent(manifest):
        asked.append('access "all" (every agent)')
    if getattr(manifest, "exact_tool_names", False):
        asked.append("tools named as written (exact_tool_names)")
    if _waits(manifest):
        asked.append("tools that wait (a tool's waits)")
    return f"{manifest.label} asks for {', '.join(asked)}, which only an app that comes with Lighthouse may have"


def _for_every_agent(manifest: Any) -> bool:
    """(1.13) Whether the app is for every agent (access "all"), which only an app that comes with Lighthouse may be."""
    return getattr(manifest, "access", None) == ALL


def _asks_first_party(manifest: Any) -> bool:
    return (any(_has(manifest, c) for c in FIRST_PARTY_ONLY) or _system_slot(manifest) is not None
            or _for_every_agent(manifest) or bool(getattr(manifest, "exact_tool_names", False)) or _waits(manifest))


def _waits(manifest: Any) -> bool:
    """(1.15) Whether a tool of the app waits (its `waits`), which only an app that comes with Lighthouse's may."""
    return any(getattr(t, "waits", None) is not None for t in getattr(manifest, "tools", ()) or ())


def _system_refusal(manifest: Any, call: str, system: "definition.Call", first_party: bool) -> str:
    if not first_party:
        return (f"{call}: Lighthouse's system tier -- only an app that comes with Lighthouse may make it, and "
                f"{manifest.label} is not one")
    return f"{call}: {_asks(manifest, system.capability)}"


def first_party_refusal(manifest: Any, shipped: Iterable[str] = ()) -> Optional[str]:
    """Why app `manifest` may not have what it asks -- a capability only a first party app may ask (FIRST_PARTY_ONLY),
    asked by one that is not -- in words the user reads; None: it may."""
    if not _asks_first_party(manifest):
        return None
    return install_refusal(manifest, first_party(manifest, shipped))


def install_refusal(manifest: Any, first_party: bool) -> Optional[str]:
    """`first_party_refusal`, the app first party or not as the caller found it (vectors/capabilities.json's
    `install`)."""
    if first_party or not _asks_first_party(manifest):
        return None
    return _first_party_only(manifest)


def arguments(call: "definition.Call", args: Dict[str, Any]) -> None:
    """Invalid unless `args` are the call's: each required one given, none it doesn't take, each of its type."""
    declared = {p.rstrip("?"): (p, t) for p, t in call.params.items()}
    unknown = [k for k in args if k not in declared and k not in CARRIED]
    if unknown:
        raise Invalid(f"{call.name}: takes no {', '.join(sorted(unknown))} (it takes {', '.join(declared) or 'nothing'})")
    for name, (raw, kind) in declared.items():
        if args.get(name) is None:
            if not raw.endswith("?"):
                raise Invalid(f"{call.name}: {name} is required")
            continue
        ok = _JSON.get(kind)
        value = args[name]
        if ok is not None and (not isinstance(value, ok) or (kind in ("integer", "number") and isinstance(value, bool))):
            raise Invalid(f"{call.name}: {name} is {kind}, not {type(value).__name__}")


def check(manifest: Any, call: str, args: Dict[str, Any], attached: Collection[str] = (),
          side: str = definition.BACKEND, first_party: bool = False) -> None:
    """Whether app `manifest` may make `call` with `args` from `side` ("backend" or "panel"), bound to an instance whose
    attached agents are `attached` (module doc) -- the app first party or not, as the caller found it (`first_party`,
    the function's): NotFound, no such call; Invalid, not its arguments; Refused, not its to make. None: it may."""
    public, system = definition.CALLS.get(call), definition.SYSTEM.get(call)
    if public is None and system is None:
        raise NotFound(f"{call}: no such call")
    tier = system is not None and first_party and _has(manifest, system.capability)
    c = system if tier else public
    if c is None:                                            # the system tier's alone, and not this app's to make
        raise Refused(_system_refusal(manifest, call, system, first_party))
    if c.where == definition.PANEL and side != definition.PANEL:
        raise Refused(f"{call}: the panel's alone (lighthouse.ui), not the backend's")
    if c.where == definition.BACKEND and side == definition.PANEL:
        raise Refused(f"{call}: the backend's alone, not the panel's")
    try:
        arguments(c, args)
    except Invalid:
        if system is None or c is system:
            raise
        arguments(system, args)                              # the system tier's own arguments: refused, not invalid
        raise Refused(_system_refusal(manifest, call, system, first_party)) from None
    if tier and call == "tree.regroup" and args.get("from_group") is not None and not _has(manifest, "organize"):
        # (step 35) a group merged whole into another: `organize`'s too, not `regroup`'s alone (Chat's: an agent's own)
        raise Refused(f"{call}: a group merged into another (from_group) -- {_asks(manifest, 'organize')}")
    if tier:                                                 # any agent of the home: its system capability is all
        return
    channel = args.get("channel")
    mine = channel in attached
    if call in ("agents.send", "agents.answer", "agents.interrupt"):
        if mine and (_has(manifest, "message_agents") or _has(manifest, "message_actors")):
            return
        if not mine and _has(manifest, "message_actors"):
            return
        raise Refused(_asks(manifest, "message_agents") if mine else
                      f"{channel}: not an agent attached to this {manifest.label}, and {_asks(manifest, 'message_actors')}")
    if call == "agents.start":
        need = "message_agents" if args.get("attach", True) is not False else "message_actors"
        if not _has(manifest, need):
            raise Refused(_asks(manifest, need))
        return
    if call in ("apps.use", "apps.call"):
        app = args.get("app")
        if app == getattr(manifest, "name", None):
            raise Refused(f"{call}: {manifest.label}'s own tools are its own to run, not another app's to call")
        if app not in (getattr(manifest.capabilities, "uses", None) or ()):
            raise Refused(f"{app}: not an app {manifest.label} uses (capabilities.uses names the apps it may)")
        return
    if call in ("agents.list", "agents.states") and args.get("all") and not _has(manifest, "actors"):
        raise Refused(_asks(manifest, "actors"))
    if call == "agents.state" and not mine and not _has(manifest, "actors"):
        raise Refused(f"{channel}: not an agent attached to this {manifest.label}, and {_asks(manifest, 'actors')}")
    if call == "agents.transcript" and not mine:
        raise Refused(f"{channel}: not an agent attached to this {manifest.label}: only theirs is read")
    if call == "agents.close" and not mine:
        raise Refused(f"{channel}: not an agent attached to this {manifest.label}: only its own are closed")
    if call in ("events.read", "events.subscribe"):
        types = [str(t) for t in args.get("types") or []]
        refused = [t for t in types if not manifest.may_read(t)]
        if refused:
            raise Refused(f"{', '.join(refused)}: not event types {manifest.name} may read (its own, the context "
                          f"types, the host's records of it, and those its capabilities.reads names)")
    if call == "events.insert":
        kinds = [e.get("type") if isinstance(e, dict) else None for e in args.get("events") or []]
        refused = [str(t) for t in kinds if not isinstance(t, str) or not manifest.may_insert(t)]
        if refused:
            raise Refused(f"{', '.join(refused)}: not event types {manifest.name} may insert (its own, declared, or "
                          f"context_stream, environment_update)")
        told = {t for t in kinds if t in CONTEXT_TYPES or t in EXECUTOR_TYPES}
        if told and not _has(manifest, "context"):
            raise Refused(f"{', '.join(sorted(told))}: what agents are told, and {_asks(manifest, 'context')}")
    if call == "badges.set":
        badge = args.get("badge")
        if not any(b.name == badge for b in getattr(manifest, "badges", ())):
            raise Refused(f"{badge}: not a badge {manifest.label} declares ([[badges]])")
        if not mine and not _has(manifest, "actors"):
            raise Refused(f"{channel}: not an agent attached to this {manifest.label}, and {_asks(manifest, 'actors')}")
        _no_longer(call, args, (("value", BADGE_CHARS), ("tip", TIP_CHARS)))
    if call == "status.set":
        item = args.get("item")
        if not any(x.name == item for x in getattr(manifest, "status", ())):
            raise Refused(f"{item}: not a status item {manifest.label} declares ([[status]])")
        _no_longer(call, args, (("text", STATUS_CHARS), ("tip", TIP_CHARS)))
    if c.capability and not _has(manifest, c.capability):
        raise Refused(_asks(manifest, c.capability))


def _no_longer(call: str, args: Dict[str, Any], limits: Iterable[tuple]) -> None:
    for key, most in limits:
        if len(args.get(key) or "") > most:
            raise Invalid(f"{call}: {key} is {most} characters at most")


def _under(path: str, folder: str) -> bool:
    top = os.path.realpath(folder)
    try:
        return os.path.commonpath([path, top]) == top
    except ValueError:                                     # another drive
        return False


def served_file(manifest: Any, named: Dict[str, Any], folders: Iterable[Optional[str]]) -> str:
    """The real path (its links followed) of the file a request's answer names (`named`: Response.file_at's {path,
    root?}), if the app may serve it: a regular file under one of `folders` -- what the one asking gives: the app's
    data folder, the instance's folder, the app's own folder -- or, `root` named and the app asking `docs`, under
    `root`, as the shared files reach a file (any root, as docs.* take one). Refused: none of those (or not an
    absolute path); NotFound: nothing there, or not a file."""
    path, root = named.get("path"), named.get("root")
    if not isinstance(path, str) or not os.path.isabs(path) or "\0" in path:
        raise Refused(f"{manifest.label}: a file is served by its absolute path, not {str(path)[:200]!r}")
    real = os.path.realpath(path)
    allowed = [f for f in folders if f]
    if root:
        if not isinstance(root, str) or not os.path.isabs(root):
            raise Refused(f"{manifest.label}: a file's root is an absolute path, not {str(root)[:200]!r}")
        if not _has(manifest, "docs"):
            raise Refused(f"{path}: served under a root of the shared files, and {_asks(manifest, 'docs')}")
        allowed = [root]
    if not any(_under(real, f) for f in allowed):
        raise Refused(f"{path}: not a file {manifest.label} may serve (its data folder, the instance's folder, its own "
                      f"folder{', or under the root it names' if root else ''})")
    if not os.path.isfile(real):
        raise NotFound(f"{path}: no such file")
    return real


def refusal(manifest: Any, call: str, args: Dict[str, Any], attached: Collection[str] = (),
            side: str = definition.BACKEND, first_party: bool = False) -> Optional[str]:
    """`check`'s refusal in words, None when it may (or the call is not its to refuse but malformed: `check` says)."""
    try:
        check(manifest, call, args, attached, side, first_party)
    except Refused as exc:
        return str(exc)
    return None


__all__ = ["check", "refusal", "arguments", "served_file", "first_party", "first_party_refusal", "install_refusal",
           "CARRIED", "FIRST_PARTY_ONLY", "FIRST_PARTY_ENV"]
