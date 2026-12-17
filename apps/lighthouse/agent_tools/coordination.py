"""(37.3b) The lighthouse app's coordination tools (backend.py registers them): what agents ask of one another, by the
names they always called them. send, new, close, wait and the reads are made as the calling agent (coordinate's
actors.call_as: the agent layer's rules -- whom it reaches, the envelope, a new agent's harness and folder -- and its
answer, as the tool always answered); when, watches and unwatch are the app's, its watches told by its look
(keeper.py). A new subagent not started to stay, or a follow-up its starter sends one closed once it answered, comes
with its grant to close it once it has answered: kept.

Every answer is the tool's of before: compact JSON, nulls left out; a refusal the call's error, in the platform's or the
agent layer's words."""
import json
from typing import Any, Callable, Dict

from lighthouse_app import LighthouseError, ToolResult

from .keeper import Keeper

#: The agent calls made as the calling agent (coordinate's actors.call_as), by their tools' names.
PASSED = ("send", "new", "close", "wait", "list", "show", "who", "coordinators", "apps")


def _call(caller) -> str:
    return getattr(caller, "call", None) or ""


def _plain(v: Any) -> Any:
    """`v` with its nulls left out (the platform's answerText)."""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


def _text(v: Any) -> ToolResult:
    return ToolResult.text(json.dumps(_plain(v), separators=(",", ":"), ensure_ascii=False))


def _passed(op: str, keeper: Keeper) -> Callable:
    def answer(ask, args: dict, caller) -> ToolResult:
        given = dict(args)
        if "with_agents" in given:                  # (the tool's word; the agent layer's call takes with_actors)
            given["with_actors"] = given.pop("with_agents")
        got = ask.actors.call_as(_call(caller), op, given)
        if got.get("grant") and got.get("subagent") and getattr(caller, "channel", None):
            keeper.add_subagent(str(got["subagent"]), str(caller.channel), str(got["grant"]))
        return ToolResult(list(got.get("content") or []), bool(got.get("isError")))
    answer.__name__ = f"agents_{op}"
    return answer


def handlers(keeper: Keeper) -> Dict[str, Callable]:
    def when(ask, args: dict, caller) -> ToolResult:
        got = ask.grants.mint(_call(caller), str(args.get("ref") or ""))
        target = dict(got.get("target") or {})
        w = keeper.add_watch(str(caller.channel), {**target, "group": got.get("group") or target.get("group"),
                                                   "status": got.get("status") or target.get("status")},
                             str(args.get("note") or ""), str(got["grant"]))
        return _text({"watch": w["id"], "target": target, "note": w["note"]})

    def watches(ask, args: dict, caller) -> ToolResult:
        mine = keeper.watches_of(str(caller.channel))
        shown = ask.actors.shown(_call(caller), [w["target"] for w in mine])["shown"] if mine else []
        return _text({"watches": [{"watch": w["id"], "note": w["note"], "created": w["created"], "target": t}
                                  for w, t in zip(mine, shown)]})

    def unwatch(ask, args: dict, caller) -> ToolResult:
        try:
            n = int(str(args.get("watch")).strip())
        except ValueError:
            return ToolResult.error("which watch? Its number, as `lighthouse agents watches` lists it")
        w = keeper.watch_of(str(caller.channel), n)
        if w is None or not ask.grants.revoke(_call(caller), w["grant"]).get("revoked"):
            return ToolResult.error(f"you have no watch {n} waiting")    # (being told now: the telling won)
        keeper.end_watch(w, "dropped")
        return _text({"dropped": n})

    out: Dict[str, Callable] = {f"agents_{op}": _passed(op, keeper) for op in PASSED}
    out.update({"agents_when": when, "agents_watches": watches, "agents_unwatch": unwatch})
    return {name: _refusals(fn) for name, fn in out.items()}


def _refusals(fn: Callable) -> Callable:
    """`fn`, a refusal of the platform's or the agent layer's its call's error, in their words."""
    def answer(ask, args: dict, caller) -> Any:
        try:
            return fn(ask, args, caller)
        except LighthouseError as exc:
            return ToolResult.error(str(getattr(exc, "message", "") or exc))
    answer.__name__ = fn.__name__
    return answer
