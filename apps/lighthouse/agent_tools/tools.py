"""What each of the lighthouse app's tools answers (backend.py registers them), given `ask` -- the system tier's calls of
the instance the call came to (lighthouse_app's system.at(here)) -- the call's arguments, and its caller, whose `call` is
the id each of the platform's answers is asked by: the agent whose call it is, never one this app names.

    apps_list      every app agents are told of: what it is, who may use it, an agent of its own, its tools' names
    apps_help      one app's instructions and each of its tools with what it takes
    apps_mine      the instances the agent may use now, why, each one's other agents and its pane's link
    apps_call      a tool of an app called as the agent's own (agents given it by name call it themselves)
    platform_ls    one place of the list as the agent sees it
    agents_*       `lighthouse agents`' list operations (LIST_OPS), their answers as JSON, as the command reads them"""
import json
from typing import Any, Callable, Dict, List

from lighthouse_app import Invalid, ToolResult

#: Who may use an app's instances, in the words agents read (the platform's told.ts's WHO).
WHO = {"task": "every agent of the group", "group": "every agent of the group", "all": "every agent"}
#: `lighthouse agents`' list operations, by their tools' names here.
LIST_OPS = ("folders", "save", "unsave", "move", "folder", "alone")
#: The arguments each list operation passes on, as the command gives them (the platform's commands/actors.ts).
LIST_ARGS = ("ref", "folder", "unfiled", "do", "name", "to", "group", "refs")


def _call(caller) -> str:
    return getattr(caller, "call", None) or ""


def _apps(ask, caller) -> Dict[str, Any]:
    return ask.agents.told(_call(caller))


def _on(where: Dict[str, Any]) -> str:
    """Where an app or an instance runs, as agents read it: "on <name> · <machine>"."""
    return f"on {where.get('name')}" + (f" · {where['machine']}" if where.get("machine") else "")


def _elsewhere(m: Dict[str, Any]) -> str:
    """(2026-12-15) The words for an app only other Lighthouse instances host (its `on`); "": one hosted here."""
    on = m.get("on") or []
    return f"Installed {' and '.join(_on(w) for w in on)}, not here: its calls run there. " if on else ""


def apps_list(ask, args: dict, caller) -> str:
    """Every app agents are told of, each in a line (the platform's apps_list of before, word for word) -- (2026-12-15)
    one only another Lighthouse instance hosts said so, and those another hosts that need a newer Lighthouse here."""
    told = _apps(ask, caller)
    apps: List[Dict[str, Any]] = told.get("apps") or []
    newer: List[Dict[str, Any]] = told.get("newer") or []
    if not apps and not newer:
        return "No app is installed."
    lines = []
    for m in apps:
        names = ", ".join(t.get("as") or t["name"] for t in m.get("tools") or []) or "none"
        lines.append(f"- {m['label']} ({m['name']}): {m.get('description') or m['label']}. "
                     f"Used by {WHO.get(m.get('access'), m.get('access'))}. "
                     + ("It can start with an agent of its own. " if (m.get("agent") or {}).get("offered") else "")
                     + _elsewhere(m)
                     + f"Tools: {names}.")
    out = "Apps installed:\n" + "\n".join(lines) + "\n\napps_help <app> gives one's instructions and its tools."
    if newer:
        out += "\n\nNot offered here:\n" + "\n".join(
            f"- {x['label']} ({x['name']}) {' and '.join(_on(w) for w in x.get('on') or [])} needs a newer Lighthouse "
            f"here. {x.get('why') or ''}".rstrip() for x in newer)
    return out


def apps_help(ask, args: dict, caller) -> str:
    """One app's instructions and its tools (the platform's apps_help of before, word for word)."""
    name = str(args.get("app") or "")
    apps: List[Dict[str, Any]] = _apps(ask, caller).get("apps") or []
    m = next((x for x in apps if x["name"] == name or x["label"].lower() == name.lower()), None)
    if m is None:
        raise Invalid(f"{name or '(none)'}: no such app installed ({', '.join(x['name'] for x in apps) or 'none'})")
    listed = [{"name": t.get("as") or t["name"], "description": t.get("description", ""),
               "arguments": t.get("input_schema", {})} for t in m.get("tools") or []]
    about = (m.get("told") or m.get("description") or "").strip()
    takes = any(t.get("respond", True) is not False for t in m.get("tools") or [])
    return (f"# {m['label']} ({m['name']})\nUsed by {WHO.get(m.get('access'), m.get('access'))}."
            + (f" {_elsewhere(m).strip()}" if m.get("on") else "") + f"\n\n{about}\n\n## Tools\n"
            + json.dumps(listed, indent=1, ensure_ascii=False)
            + ("\n\nEach also takes `instance`: which one, if you may use more than one." if takes else "")
            + "\n\nA tool you were not given by name: apps_call with `app`, `tool` and `arguments`.")


def apps_mine(ask, args: dict, caller) -> str:
    """The instances the agent may use now (the platform's apps_mine of before, word for word)."""
    got = ask.access.usable(_call(caller))
    head = ("The instances you may use now: every one open in your group. An app with none open, one is opened for "
            "you on first use.")
    mine = got.get("instances") or []
    if not mine:
        return head + "\nNone is open for you now."
    lines = []
    for i in mine:
        where = f" in {i['folder']}" if i.get("folder") else ""
        why = f": {i['why']}" if i.get("why") else ""
        others = i.get("others") or []
        on = f" {_on(i['on'])}" if i.get("on") else ""  # (another Lighthouse instance's: where it runs)
        lines.append(f"- {i['shown']}{where}{on}{why}" + (f" (with agents {', '.join(others)})" if others else "")
                     + (f" -- link: {i['link']}" if i.get("link") else ""))
    linked = any(i.get("link") for i in mine)
    return head + "\n" + "\n".join(lines) + (
        "\nTo point the user to one, link it in your reply: [its name](its link) -- a click shows it." if linked else "")


def apps_open(ask, args: dict, caller) -> str:
    """Open an app instance in the agent's group and return its id and pane link."""
    app = str(args.get("app") or "").strip()
    if not app:
        raise Invalid("apps_open: `app` (apps_list gives the names)")
    return json.dumps(ask.apps.open_as(_call(caller), app), separators=(",", ":"), ensure_ascii=False)


def apps_call(ask, args: dict, caller) -> ToolResult:
    """A tool of an app called as the agent's own: `app`, `tool` (its name as apps_help lists it, or its own short
    name), `arguments`, and `instance` where it may use more than one."""
    app = str(args.get("app") or "").strip()
    tool = str(args.get("tool") or "").strip()
    if not app or not tool:
        raise Invalid("apps_call: `app` and `tool` (apps_help lists an app's tools)")
    m = next((x for x in _apps(ask, caller).get("apps") or [] if x["name"] == app), None)
    exact = bool(m and m.get("exact_tool_names"))
    if not exact and not tool.startswith(app + "_"):
        tool = f"{app}_{tool}"
    inner = args.get("arguments")
    given = {k: v for k, v in args.items() if k not in ("app", "tool", "arguments", "instance")}
    given.update(inner if isinstance(inner, dict) else {})
    if args.get("instance"):
        given["instance"] = str(args["instance"])
    got = ask.tools.call_as(_call(caller), tool, given)
    return ToolResult(list(got.get("content") or []), bool(got.get("isError")))


def platform_ls(ask, args: dict, caller) -> str:
    """One place of the list as the agent sees it."""
    return ask.tree.ls(_call(caller), str(args.get("path") or ""))


def _list_op(op: str) -> Callable:
    def answer(ask, args: dict, caller) -> str:
        given = {k: args[k] for k in LIST_ARGS if k in args and args[k] is not None}
        got = ask.actors.list_op(_call(caller), op, given)
        return json.dumps(got, separators=(",", ":"), ensure_ascii=False)
    answer.__name__ = f"agents_{op}"
    return answer


HANDLERS: Dict[str, Callable] = {"apps_list": apps_list, "apps_help": apps_help, "apps_mine": apps_mine,
                                 "apps_open": apps_open, "apps_call": apps_call, "platform_ls": platform_ls,
                                 **{f"agents_{op}": _list_op(op) for op in LIST_OPS}}
