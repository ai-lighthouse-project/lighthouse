"""What the agent layer calls back over its socket (DESIGN.md, "The socket"): the services the application registers as
it connects (client.py: its hello names them), each a named interface whose calls the agent service makes of it
(lighthouse/agents/service/process.py) -- `<service>.<call>` on the wire, agent_api.json's `callbacks` -- and what each
call does while no application is connected.

    SERVICES             {name: Service}: "contributions" (contributions.py's ContributionsProvider) and
                         "application" (application.py's Application)
    Service              a service: its interface, each call's rule with no application (`away`), what answers for none,
                         and the events the application sends the daemon of it
    declared(service, call)   a call back as AgentAPI's data declares it (declared.py's CALLBACKS, read off the
                         generated Protocols of protocols/agent_api.json): its parameters, their types and its
                         answer's, which its values are made again by
    serve(service, implementation, call, args)
                         a call back, as the application answers it: its arguments made their types, its answer plain

With no application connected, each call back does what its rule says (`away`, the data's: declared.py's AWAY):

    QUEUE      it answers nothing (a write, or the application told of a change): kept, in order, and told to the next
               application to connect before anything else (the daemon says it is ready only then)
    LAST       a read: the last answer seen to the same call with the same arguments, else the answer of no application
               (application.py's NoApplication: no titles, nothing saved, no tasks, no apps)
    NOTHING    the answer of no application, said in the daemon's log: an agent launched then is given no tools
    REFUSE     Refused: what only the application can do (start an app's agent)
    DAEMON     answered by the daemon itself, of what the application told it (`listed`, of the event `listed`)

Standard library only, but for AgentAPI's own.
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List

from lighthouse.agents.model.ports import Application, NoApplication
from lighthouse.agents.protocols.declared import AWAY, CALLBACKS, Call
from lighthouse.agents.model.ports import NO_CONTRIBUTIONS, ContributionsProvider
from lighthouse.agents.model.errors import AgentAPIError
from lighthouse.agents.model.plain import typed

QUEUE, LAST, NOTHING, REFUSE, DAEMON = "queue", "last", "nothing", "refuse", "daemon"


@dataclass(frozen=True)
class Service:
    """A service the application registers (module doc)."""
    interface: type                                     # the Protocol whose methods are its calls (held to the data)
    absent: Any                                         # what answers for no application (NOTHING's, LAST's default)
    away: Dict[str, str] = field(default_factory=lambda: dict[str, str]())  # each call's rule, no application there


SERVICES: Dict[str, Service] = {
    # launch: as an agent is launched. listed: the application tells the agent service (its op `listed`, answered by
    # nothing) each time one of its tool servers lists its tools (the server by its url, when), which the agent
    # service keeps and answers `listed` from.
    "contributions": Service(ContributionsProvider, NO_CONTRIBUTIONS, AWAY["contributions"]),
    # reads and writes answered; groups_changed answered too, made under the change's lock (so the application answers
    # it without calling the agent service on anything that waits for that lock: `home_agents`).
    "application": Service(Application, NoApplication(), AWAY["application"]),
}


def declared(service: str, call: str) -> Call:
    """`call` of `service` as the data declares it. AgentAPIError: no such call."""
    found = CALLBACKS.get(service, {}).get(call)
    if found is None or call.startswith("_"):
        raise AgentAPIError(f"{service} has no call {call!r}")
    return found


def calls(service: str) -> List[str]:
    """The calls of a service, as the data declares them."""
    return sorted(CALLBACKS[service])


def arguments(kinds: Dict[str, Any], args: Dict[str, Any]) -> Dict[str, Any]:
    """`args`, as JSON gave them, each made its declared type again."""
    return {name: typed(kinds.get(name, Any), value) for name, value in args.items()}


def serve(service: str, implementation: Any, call: str, args: Dict[str, Any]) -> Any:
    """A call back of `service`, answered by the application's `implementation`: its answer (as Python has it: the
    client makes it plain). Its arguments go by the data's names, and are handed on as the interface takes them -- by
    position, but for those only named -- as an implementation may name its own parameters otherwise."""
    if service not in SERVICES:
        raise AgentAPIError(f"no service {service!r}")
    spec = declared(service, call)
    made = arguments(spec.kinds(), args)
    by_position: List[Any] = []
    by_name: Dict[str, Any] = {}
    for param in spec.params:
        if param.name not in made:
            continue
        if param.keyword:
            by_name[param.name] = made[param.name]
        else:
            by_position.append(made[param.name])
    method: Callable[..., Any] = getattr(implementation, call)
    return method(*by_position, **by_name)
