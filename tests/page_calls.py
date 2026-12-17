"""What the page's routes of an agent's pane answered until step 15.0 -- a message sent, its terminal opened, typed in,
resized, its agent stopped, its question answered, the sessions listed -- asked now of the system tier on the page's
own connection (lighthouse/testing/system.py; DESIGN.md, "Step 15", choice 6), for the tests that drive an
agent through them: (status, answer), the answer as the route gave it (the agent's session, as the home lists it).

    ask(port, "/api/send", {"session_id": sid, "text": "hi"})     -> (200, its session) | (409, {"error", "kind"})
    sessions(port)                                                -> every session the home lists"""

import json
import urllib.request
from typing import Any, List, Optional, Tuple

from lighthouse.testing.system import System

#: The routes of an agent's pane `ask` answers.
PANE = ("/api/send", "/api/terminal", "/api/stop", "/api/terminal/input", "/api/terminal/resize", "/api/answer")


def sessions(port: int) -> List[dict]:
    """The sessions the platform started, each as its home lists it (GET /api/home: every group's agents', and those
    on their own)."""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/home", timeout=30) as r:
        home = json.load(r)
    agents = [a for g in home.get("gatherers") or [] for a in g.get("agents") or []]
    agents += [a for a in home.get("alone") or [] if isinstance(a, dict)]
    return [a["session"] for a in agents if isinstance(a.get("session"), dict)]


def session(port: int, sid: str) -> Optional[dict]:
    return next((s for s in sessions(port) if s.get("session_id") == sid), None)


def ask(port: int, path: str, body: dict) -> Tuple[int, Any]:
    """The route `path`'s (status, answer) for `body`, made of the system tier's call that answers it now."""
    sid = str(body.get("session_id") or "")
    with System(port) as page:
        if path == "/api/send":
            args = {"channel": sid or str(body.get("channel") or ""), "text": str(body.get("text") or "")}
            args.update({k: body[k] for k in ("cid", "cols", "rows", "fullscreen") if body.get(k) is not None})
            if not sid and body.get("gatherer"):
                args["group"] = str(body["gatherer"])
            code, got = page.ask("agents.send", args)
            sid = args["channel"]
        elif path == "/api/terminal":
            code, got = page.ask("agents.terminal", {"channel": sid, "cols": int(body.get("cols") or 120),
                                                     "rows": int(body.get("rows") or 32), "open": True,
                                                     **({"fullscreen": True} if body.get("fullscreen") else {})})
        elif path == "/api/stop":
            code, got = page.ask("agents.close", {"channel": sid})
        elif path == "/api/terminal/input":
            code, got = page.ask("agents.type", {"channel": sid, "data": str(body.get("data") or "").encode()})
            return (200, {}) if code == 200 else (code, got)
        elif path == "/api/terminal/resize":
            code, got = page.ask("agents.resize", {"channel": sid, "cols": int(body["cols"]), "rows": int(body["rows"])})
            return (200, {}) if code == 200 else (code, got)
        elif path == "/api/answer":
            code, got = page.ask("agents.answer", {"channel": sid, "call": str(body.get("id") or body.get("call") or ""),
                                                   "choice": body.get("choice") or {}})
            if code == 200:
                return 200, (session(port, sid) or {}).get("answer")
            return code, got
        else:
            raise KeyError(f"{path}: no route of the page's pane before step 15.0")
    if code != 200:
        return code, got
    return 200, session(port, sid) or {}
