"""AgentAPI's calls as Python takes them (DESIGN.md, "AgentAPI"), read off what is generated of its data
(lighthouse/agents/protocols/agent_api.json, by utils/rpc's generator: protocols/agent_api.py's Handlers and its services'
Callbacks Protocols): each call's parameters -- name, Python type, default, whether it is named alone -- and its
answer, of each item for a feed. Each side of the socket makes a call's arguments and its answer their declared types
again by them (model/plain.py's `typed`): the agent service its arguments, the platform its answers, the loopback both.

    Param, Call, REQUIRED   a call's shape: `kinds()` {parameter: type}; `bind(args, kwargs)` a call made in Python,
                            by name, as Python would bind it (TypeError as Python's)
    interface()             agent_api.json, as utils/rpc reads it (the agent service serves it; its client says it)
    CALLS                   {name: Call}: every op the agent service serves of AgentAPI's (its own ops aside: SERVICE)
    SERVICE                 the agent service's own ops: attach, leave, version, listed
    CALLBACKS               {service: {name: Call}}: what the agent service calls back of the services the application
                            registers (callbacks.py), each `<service>.<name>` on the wire
    AWAY                    {service: {name: rule}}: each call back's rule while no application is connected (the
                            data's `away`)
    AGENT_CALLS             the calls an agent makes (the ops with `for_agents`: 11.0, made by the platform as that
                            agent), by name: each a tool of the platform's MCP server by that name -- the lighthouse app's
                            since 37.3b (DESIGN.md, "Step 26", 3; "Step 37") -- which a launch lets the agent call
                            unasked (runtime/launch.py's `contributed_args`)
    APP_OWN_CALLS           (11.0) the tools agents always called unasked that the lighthouse app answers alone, no call
                            of the agent layer's behind them: its watches (37.3b)
    AGENT_TOOLS             both, in the order agents always had them (a launch's unasked tools)

Standard library only, but for the generated module and utils/rpc.
"""

import inspect
import os
import typing
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from lighthouse.agents.protocols import agent_api
from lighthouse.utils import rpc

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "protocols", "agent_api.json")
#: The agent service's own ops: not AgentAPI's calls (the group "service")
SERVICE = ("attach", "leave", "version", "listed")


class _Required:
    def __repr__(self) -> str:
        return "REQUIRED"


REQUIRED: Any = _Required()      # a parameter with no default


@dataclass(frozen=True)
class Param:
    name: str
    kind: Any                    # its Python type, which `typed` makes its JSON value of
    default: Any = REQUIRED
    keyword: bool = False        # named alone (keyword-only)


@dataclass(frozen=True)
class Call:
    name: str
    params: Tuple[Param, ...] = ()
    returns: Any = None          # the answer's Python type; a feed's (`feed`): each item's
    feed: bool = False

    def kinds(self) -> Dict[str, Any]:
        """{parameter: its type}."""
        return {p.name: p.kind for p in self.params}

    def bind(self, args: Tuple[Any, ...], kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """The arguments of a call made in Python, by name, as Python would bind them to its parameters -- those
        given alone (none filled in by its defaults). TypeError as Python's for what does not bind."""
        out: Dict[str, Any] = {}
        positional = [p for p in self.params if not p.keyword]
        if len(args) > len(positional):
            raise TypeError(f"{self.name}() takes {len(positional)} positional arguments but {len(args)} were given")
        for p, value in zip(positional, args):
            out[p.name] = value
        names = {p.name for p in self.params}
        for key, value in kwargs.items():
            if key not in names:
                raise TypeError(f"{self.name}() got an unexpected keyword argument {key!r}")
            if key in out:
                raise TypeError(f"{self.name}() got multiple values for argument {key!r}")
            out[key] = value
        missing = [p.name for p in self.params if p.default is REQUIRED and p.name not in out]
        if missing:
            raise TypeError(f"{self.name}() missing required arguments: {', '.join(missing)}")
        return out


_interface = rpc.Interface.load(DATA)


def interface() -> rpc.Interface:
    return _interface


def _call(protocol: type, op: rpc.Op) -> Call:
    """`op` as its Protocol's method types it (its annotations resolved in the generated module)."""
    method = getattr(protocol, op.name)
    hints = typing.get_type_hints(method, dict(vars(agent_api)))
    params: List[Param] = []
    for p in list(inspect.signature(method).parameters.values())[1:]:
        params.append(Param(p.name, hints.get(p.name, Any),
                            REQUIRED if p.default is inspect.Parameter.empty else p.default,
                            p.kind is inspect.Parameter.KEYWORD_ONLY))
    returns = hints.get("return")
    if op.feed:
        returns = (typing.get_args(returns) or (Any,))[0]          # Iterator[T]: each item's
    elif returns is type(None):
        returns = None
    return Call(op.name, tuple(params), returns, op.feed)


CALLS: Dict[str, Call] = {name: _call(agent_api.Handlers, op) for name, op in _interface.ops.items()
                          if op.served and name not in SERVICE}
AGENT_CALLS: Tuple[str, ...] = tuple(name for name, op in _interface.ops.items() if op.for_agents)
APP_OWN_CALLS: Tuple[str, ...] = ("actors_when", "actors_watches", "actors_unwatch")
#: (37.3c) every tool agents always called by these names, in the order they always had: the app's own where they were
#: -- each by its tool's name, agents_* for the call actors_* (DESIGN.md, "Agent, not actor": the platform's
#: actor_tools.ts's agentToolName)
AGENT_TOOLS: Tuple[str, ...] = tuple("agents_" + x[len("actors_"):] if x.startswith("actors_") else x
                                     for name in AGENT_CALLS
                                     for x in ((name, *APP_OWN_CALLS) if name == "actors_apps" else (name,)))
OWN: Dict[str, Call] = {name: _call(agent_api.Handlers, _interface.ops[name]) for name in SERVICE}


def _protocol_of(service: str) -> type:
    """The Protocol generated of a service's call backs: `<Service>Callbacks`."""
    return getattr(agent_api, "".join(part[:1].upper() + part[1:] for part in service.split("_")) + "Callbacks")


CALLBACKS: Dict[str, Dict[str, Call]] = {service: {name: _call(_protocol_of(service), op) for name, op in ops.items()}
                                         for service, ops in _interface.callbacks.items()}
AWAY: Dict[str, Dict[str, str]] = {
    service: {name: str(spec.get("away") or "nothing") for name, spec in given["ops"].items()}
    for service, given in _interface.data.get("callbacks", {}).items()}
