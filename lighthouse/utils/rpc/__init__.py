"""One request protocol for every service of a home (DESIGN.md, "Step 22", "How it runs: `utils/rpc` and
`core/services`"): framing, a server with lanes, clients in Python (threads and asyncio) and TypeScript (client.ts),
and interfaces declared as data with clients generated from them (generate.py). Built from the agent service's link
(lighthouse/agents/api/wire.py, gone since step 22.3: the agent service serves agent_api.json on rpc) and the context
server's worker (its lanes, its hold, `hung_up`). Standard library only;
it belongs to no layer: any may import it.

FRAMES (frames.py). Over a Unix socket, both ways, each message is a header line of JSON -- an object -- then the
`bytes` raw bytes it says. Whatever routes a message reads its header alone: the body (a call's whole history) is
passed on unread, and parsed by whoever answers it.

    request     {"id": n, "op": "<name>", "key"?: "...", "lane"?: "...", "tell"?: true, "bytes"?: m}
                then its arguments, a JSON object (none: {})
    answer      {"id": n, "bytes"?: m} then its value as JSON (none: null)
    error       {"id": n, "error": "<kind>", "message": "...", "details"?: {...}}       (errors.py)
    feed        {"id": n, "feed": true}, then {"id": n, "item": true, "bytes"?: m} + an item, each as it comes, until
                {"id": n, "end": true} -- or an error
    cancel      {"cancel": n}: request n no longer wanted -- its handler's `stopped()` turns true, a feed ends
                at its next item

A request's id is its asker's: each side numbers its own, and an answer names the asker's id -- so either side may ask
(a server's handler calls back a client that answers: `current().link`). A request is answered by exactly one last
message (an answer, an error, a feed's end or error), whatever came of it, but a `tell`, answered by nothing.

HELLO. A connection's first request is `hello`, its body the client's {"protocol", "interface"?, "version"?,
"caller"?, ...}; the server answers its own {"protocol", "interface", "version", "pid", ...}, or refuses it (Mismatch,
and closes): another protocol, another interface, a version it does not serve (interface.py's `compatible`: the same
major, a minor no newer). `ping` -- answered by the server itself, its hello and {"pong": true} -- needs nothing but
the hello. A pool's front answers `pool` too (core/services).

SERVING (server.py). `serve(socket, interface, handlers, lanes=...)`: each request checked against the interface
(Invalid; `check_args=False`: its arguments handed on as they came, a service that types them itself), run in its lane
(one lane's in order, lanes side by side) -- or, an op declared "inline", on its connection's reading thread, answered
`later` by whoever does its work -- told when its client hangs up, answered; a graceful stop. CLIENTS: client.py (`connect`), aio.py (`AsyncClient`), client.ts. INTERFACES: interface.py (the data),
generate.py (`python -m lighthouse.utils.rpc.generate <interface.json> [--check]`).
"""

from .client import Client, Feed, connect, ping
from .errors import (KINDS, Error, Invalid, Lost, Mismatch, NotFound, Refused, TimedOut, Unavailable, failure,
                     raised)
from .frames import PROTOCOL
from .interface import Interface, Op, Param, compatible
from .link import Link
from .server import LATER, HeaderLanes, LanePolicy, Request, Server, current, serve

__all__ = ["Client", "Feed", "connect", "ping", "KINDS", "Error", "Invalid", "Lost", "Mismatch", "NotFound", "Refused",
           "TimedOut", "Unavailable", "failure", "raised", "PROTOCOL", "Interface", "Op", "Param", "compatible",
           "Link", "LATER", "HeaderLanes", "LanePolicy", "Request", "Server", "current", "serve"]
