"""The platform's system tier, called as its own page calls it -- over the page's own connection (/_lighthouse/ws on the
platform's origin: panel.py's `Panel.page`) -- for what no route of the platform answers (since step 15.0, the routes
only Lighthouse's own tests asked are gone: DESIGN.md, "Step 15", choice 6): an agent's pane (agents.send, answer,
terminal, transcript, history, ...), the home arranged (groups.*, agents.rename, ...), an app started with its agent
(apps.start).

    with System(port) as s:                    # the page's connection to the platform at `port` (any server's)
        s.call("agents.send", {...})           # {"value": ...}, {"stream": id}, or {"error": kind, "message": why}
        s.ask("tree.rename", {...})            # (status, answer): 200 and its value, or the error's status (STATUS)
                                               # and {"error": why, "kind": kind} -- as a route's answer was
        s.value("agents.state", {...})         # its value; AssertionError: refused
        s.item(stream)                         # a stream's next item (Panel's)
    call(port, name, args)                     # one call, on a connection of its own

    python -m lighthouse.testing.system --port N <call> [JSON args]
                                               its value printed as JSON; exit 1, its error said (the desktop
                                               app's tests: an app started with its agent)"""

import argparse
import json
import sys
from typing import Any, Optional, Tuple

from .panel import Panel

#: Each error's status, as the protocol's definition gives it (lighthouse_interface's `errors`): what a route answered.
STATUS = {"invalid": 400, "refused": 403, "not_found": 404, "busy": 409, "gone": 502}


class System:
    """The page's own connection to the platform at `port` (module doc); `origin`: where it says it comes from (the
    platform's own, by default: anything else is refused, as a page elsewhere is)."""

    def __init__(self, port: int, origin: Optional[str] = None, timeout: float = 30.0):
        self.panel = Panel(port=port, origin=origin or f"http://127.0.0.1:{port}", timeout=timeout)

    def call(self, name: str, args: Optional[dict] = None) -> dict:
        return self.panel.call(name, args)

    def ask(self, name: str, args: Optional[dict] = None) -> Tuple[int, Any]:
        got = self.panel.call(name, args)
        if "error" in got:
            return STATUS.get(got["error"], 500), {"error": got.get("message", ""), "kind": got["error"]}
        return 200, got["value"] if "value" in got else got

    def value(self, name: str, args: Optional[dict] = None) -> Any:
        got = self.panel.call(name, args)
        if "error" in got:
            raise AssertionError(f"{name}: {got['error']}: {got.get('message', '')}")
        return got["value"] if "value" in got else got

    def item(self, stream: int, name: Optional[str] = None) -> Any:
        return self.panel.item(stream, name)

    def close(self) -> None:
        self.panel.close()

    def __enter__(self) -> "System":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def call(port: int, name: str, args: Optional[dict] = None, timeout: float = 30.0) -> dict:
    """`name` called with `args` on a connection of its own to the platform at `port`: {"value"}, {"stream"} or
    {"error", "message"}."""
    with System(port, timeout=timeout) as s:
        return s.call(name, args)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lighthouse.testing.system", description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", type=int, required=True, help="the platform's port (on 127.0.0.1)")
    ap.add_argument("call", help="the system tier's call, e.g. apps.start")
    ap.add_argument("args", nargs="?", default="{}", help="its arguments, as JSON")
    a = ap.parse_args(argv)
    got = call(a.port, a.call, json.loads(a.args))
    if "error" in got:
        print(f"{a.call}: {got['error']}: {got.get('message', '')}", file=sys.stderr)
        return 1
    print(json.dumps(got.get("value")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
