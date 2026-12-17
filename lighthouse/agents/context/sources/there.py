"""A context source's copy on a client, worked out there (DESIGN.md, "Step 32", 32.3d2): run on the client by its own
Lighthouse -- its node folder's run/bin/lighthouse-python, its own checkout and Python -- as a process its server's agent
service starts through that machine's supervisor (runtime/on_machine.py's There.source_spec), given what it needs on
its standard input as JSON, answering one line of JSON. The context layer's own: the runtime only names it.

    lighthouse-python -P -m lighthouse.agents.context.sources.there source
        stdin {name, token}  ->  {"spec": context source `name`'s supervisor spec for this client -- this client's
                                  Python and checkout (the app as found.runnable finds it here), its socket, data and
                                  log under the node folder (its data folder made) -- "socket"}, which the server's agent
                                  service starts on this machine's supervisor itself, so that it owns it there as it
                                  owns its home's copy (sources/clients.py); or {"refused": why, in plain words}

LIGHTHOUSE_HOME is the node folder (its server's runs' home here: never the client's own ~/.lighthouse).
"""

import json
import os
import sys
from typing import Any, Dict, List

from lighthouse.agents.context.sources import found, hosting
from lighthouse.core import home as homes


def source(asked: Dict[str, Any]) -> Dict[str, Any]:
    """Context source `name`'s copy for this client (module doc)."""
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.services import running
    at = os.path.abspath(os.path.expanduser(os.environ.get("LIGHTHOUSE_HOME") or ""))
    name, token = str(asked.get("name") or ""), str(asked.get("token") or "")
    if not os.environ.get("LIGHTHOUSE_HOME"):
        return {"refused": "no node folder named (LIGHTHOUSE_HOME): run by a client's lighthouse-python"}
    s = found.runnable(at).get(name)
    if s is None or not token:
        return {"refused": f"no context source {name or '(none named)'} in this client's Lighthouse"}
    why = s.refusal()
    if why:
        return {"refused": f"context source {name} is not run here: {why}"}
    sock = homes.source_socket(at, name)
    data = os.path.join(at, "apps", name, "data")
    log = os.path.join(at, "apps", name, "source.log")
    os.makedirs(data, exist_ok=True)
    base = hosting.base_env(sv.without_own(dict(os.environ)))
    service = hosting.source_service(s, sock, data, log, token, base)
    return {"spec": running.spec(service, at, env=base), "socket": sock}


def main(argv: List[str]) -> int:
    asked = json.loads(sys.stdin.read() or "{}")
    if argv[:1] == ["source"]:
        out = source(asked)
    else:
        out = {"refused": f"sources.there: {' '.join(argv) or 'nothing'} asked: source"}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    return 0 if not out.get("refused") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
