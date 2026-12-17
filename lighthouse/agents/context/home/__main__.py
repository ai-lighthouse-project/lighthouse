"""The context code's command line, for what still runs it as a process of its own -- the runtime's (lighthouse/agents/
runtime/launch.py's `home_command`): a build asked, the model set -- and the test harness's (insert). The
`lighthouse config` commands are lighthouse/cli/config.py's, run in the `lighthouse` command's own process; the context model
asked once is the context service's `complete` job (lighthouse/agents/context/jobs.py); what this package was is
lighthouse/agents/context/building.py.

    python -m lighthouse.agents.context.home build <group> --properties JSON [--min-messages N]
                                                        a build of the history these properties name (a
                                                        channel's, e.g.) started in the background -- an
                                                        ordinary one, adopted at its next user message --
                                                        once it has N user messages since the last; what
                                                        came of it, as JSON (`Manager.requested`)
    python -m lighthouse.agents.context.home model [NAME] [--api-base URL] [--key-env VAR]
                                                        the LLM the policies call: shown, or set in
                                                        config.toml ([context.model]) for every group
    python -m lighthouse.agents.context.home insert <group> --properties JSON --events JSON [--types JSON]
                                                        events put into the group, as the context service's
                                                        `insert` takes a harness's; each one's row, as JSON

The sessions' claims are execution's since step 22.5b (lighthouse/agents/execution/runtime/claims.py): no `claim` or
`hold` here.
"""

import argparse
import json
import os
import sys

from lighthouse.agents.context.building import ConfigError, home
from lighthouse.agents.context.interface import EventType, Property
from lighthouse.agents.context.store import paths


def cmd_model(h, model, api_base, key_env) -> int:
    """[context.model]: set what is given (a flag left out stays; "" removes it), then show it, and what overrides it
    from the environment (`Home.model_said`: `lighthouse config model`'s words)."""
    if model is not None and not model.strip():
        print("the model cannot be empty: name one, e.g. gemini/gemini-3.8-flash", file=sys.stderr)
        return 1
    if (model, api_base, key_env) != (None, None, None):
        h.set_llm(model, api_base, key_env)
    for line in h.model_said():
        print(line)
    return 0


def cmd_build(h, group: str, properties: str, min_messages: int) -> int:
    """A build the reader asked for: started in the background, not waited for (the policy's
    `request_build`, asked by a reader), for the events `properties` (a JSON object, in the policy's own
    names) name; what came of it on stdout, as JSON. Exit 1 when the group has no database, or the
    properties do not read as an object."""
    try:
        props = json.loads(properties or "{}")
    except ValueError:
        props = None
    if not isinstance(props, dict):
        print(json.dumps({"error": "--properties is a JSON object"}))
        return 1
    if not os.path.exists(paths.db_path(group)):
        print(json.dumps({"error": f"no database for gatherer {group}"}))
        return 1
    manager = h.manager(group)
    manager.init(group)
    print(json.dumps(manager.requested(group, properties=props, min_messages=min_messages)))
    return 0


def cmd_insert(h, group: str, properties: str, events: str, types: str = "[]") -> int:
    """Events put into the group -- a reader's record of what it did (the platform's: a name it gave an actor),
    as the context service's `insert` takes a harness's: each {"type", "payload", "id"?, "text"?, "properties"?}, with
    `properties` (a JSON object, in the policy's own names); a type the group does not have is added, its
    properties optional -- unless `types` declares it first: a JSON list of {"name", "properties": [{"name",
    "required"?, "identifies"?}]}, each an EventType registered as the manager registers any (an app's, declared in
    its manifest). Each event's row on stdout, as JSON: {"rows": [row id, or null when it was stored already]}. Exit 1
    when there is no such group (its settings file: one log is every group's), or an argument does not read, or an
    event or a type is not one."""
    from ..ops import BadEvent, Ops
    try:
        props, given, declared = json.loads(properties or "{}"), json.loads(events or "[]"), json.loads(types or "[]")
    except ValueError:
        props = given = declared = None
    if not isinstance(props, dict) or not isinstance(given, list) or not isinstance(declared, list):
        print(json.dumps({"error": "--properties is a JSON object, --events and --types JSON lists"}))
        return 1
    try:
        declared = [_event_type(t) for t in declared]
    except (TypeError, ValueError, KeyError) as exc:
        print(json.dumps({"error": f"--types: {exc}"}))
        return 1
    from ...settings import context as group_settings
    if not group_settings.group_exists(paths.group_dir(group)):   # not made here: a misspelled name would make one
        print(json.dumps({"error": f"no group {group}"}))
        return 1
    manager = h.manager(group)
    manager.init(group)
    try:
        for t in declared:
            manager.add_event_type(group, t)
        rows = [manager.insert(group, e) for e in Ops.events_of(manager, group, given, props)]
    except (BadEvent, TypeError, LookupError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps({"rows": rows}))
    return 0


def _event_type(t) -> EventType:
    """An EventType from its JSON: {"name", "properties": [{"name", "required"?, "identifies"?}]}."""
    if not isinstance(t, dict) or not isinstance(t.get("name"), str) or not t["name"]:
        raise ValueError(f"not an event type: {str(t)[:120]}")
    props = t.get("properties") or []
    if not isinstance(props, list) or not all(isinstance(p, dict) and isinstance(p.get("name"), str) for p in props):
        raise ValueError(f"{t['name']}: properties are a list of {{name, required?, identifies?}}")
    return EventType(t["name"], tuple(Property(p["name"], required=bool(p.get("required")),
                                               identifies=bool(p.get("identifies"))) for p in props))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lighthouse.agents.context.home")
    sub = ap.add_subparsers(dest="cmd", required=True)
    mod = sub.add_parser("model")
    mod.add_argument("model", nargs="?")
    mod.add_argument("--api-base", help='send every call to this server ("": the provider\'s own API)')
    mod.add_argument("--key-env", help='read the key from this variable ("": the provider\'s own)')
    ins = sub.add_parser("insert")
    ins.add_argument("group")
    ins.add_argument("--properties", default="{}", help="the events' properties, as a JSON object")
    ins.add_argument("--events", required=True, help='the events, as a JSON list of {"type", "payload", ...}')
    ins.add_argument("--types", default="[]", help='event types to declare first, as a JSON list of {"name", '
                     '"properties": [{"name", "required", "identifies"}]}')
    bu = sub.add_parser("build")
    bu.add_argument("group")
    bu.add_argument("--properties", default="{}", help="the events' properties, as a JSON object")
    bu.add_argument("--min-messages", type=int, default=0, help="only with this many user messages since the last build")
    a = ap.parse_args(argv)
    h = home()
    try:
        if a.cmd == "model":
            return cmd_model(h, a.model, a.api_base, a.key_env)
        if a.cmd == "insert":
            return cmd_insert(h, a.group, a.properties, a.events, a.types)
        return cmd_build(h, a.group, a.properties, a.min_messages)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
