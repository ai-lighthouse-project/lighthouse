"""The relay and runner's rendezvous for a harness change on the same machine."""

import asyncio
import json
import re
import sqlite3
import time
import uuid
from contextlib import nullcontext, closing
from pathlib import Path
from typing import Any, Optional, cast

from lighthouse.agents import db
from lighthouse.agents.execution.model_calls.relay import Answer
from lighthouse.agents.model import harness_history
from lighthouse.core import home

WAIT = 240

def request_path(channel: str, run: str) -> Optional[Path]:
    if not re.fullmatch(r"[\w-]{1,128}", channel) or not re.fullmatch(r"[0-9]{1,16}", run):
        return None
    return Path(home.agent_folder(), "harness-switch", f"{channel}.{run}.json")


def write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}")
    try:
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read(path: Path) -> Optional[dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # JSON object keys are strings. Callers still decide which fields to accept.
        return cast(dict[str, Any], data) if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def receipt(path: Path, switch_id: str) -> Path:
    return path.with_name(f"{path.name}.{switch_id}.ready")


def _opened(group: str):
    conn = db.harness_log(group)
    return closing(conn) if conn is not None else nullcontext()


def record_boundary(group: str, channel: str, event_id: str, previous: Optional[str],
                    source: str, target: str) -> None:
    """Append the switch after the outgoing history, in the log the replacement will read."""
    from lighthouse.agents.protocols import context_client
    from lighthouse.utils import rpc

    root = home.lighthouse()
    with _opened(group) as conn:
        after = harness_history.marker_row(conn, channel, previous) if conn is not None else None
        if previous and after is None:
            raise RuntimeError("The current harness binding is unavailable in the context log.")
        final = harness_history.final_reply(conn, channel, after) if after is not None else []
    properties = {"channel": channel}
    event = {"type": "harness", "id": event_id, "payload": {
        "harness": target, "switched_from": source, "final_reply": final}}
    if home.copied(root):
        # The outgoing hook inserted its last input into this same owner log. The
        # log's outbox keeps the marker after those inputs when it uploads them.
        try:
            client = context_client.connect(home.context_socket(root), connect_wait=1.0, timeout=5.0, name="harness switch")
            try:
                client.insert(group=group, events=[event], properties=properties)
            finally:
                client.rpc.close()
        except rpc.Error:
            # The request can commit just before the connection goes away.
            pass
    else:
        from lighthouse.agents.execution.runtime import actions

        actions.insert(group, [dict(event, properties=properties)])
    try:
        with _opened(group) as conn:
            stored = conn is not None and harness_history.marker_row(conn, channel, event_id) is not None
    except sqlite3.Error:
        stored = False
    if not stored:
        raise RuntimeError("The harness change is unavailable in the context log.")


async def intercept(client, request, group: str, channel: str, harness: str, adaptor, items: list, cwd: Optional[str]):
    run = str(getattr(request, "run", None) or "")
    path = request_path(channel, run)
    if path is None:
        return None
    pending = read(path)
    if not pending or pending.get("source") != harness or pending.get("expires", 0) <= time.time():
        return None
    switch_id = pending.get("id")
    if not isinstance(switch_id, str) or not re.fullmatch(r"[0-9a-f]{32}", switch_id):
        return None
    ready = receipt(path, switch_id)
    # Keep the response and completed tool outputs the outgoing harness carried back.
    # The request itself is never sent to the provider after the receipt is written.
    if not ready.exists():
        events = adaptor.to_events(items)
        if events:
            properties = {"channel": channel}
            if cwd:
                properties["cwd"] = cwd
            result = await client.insert(group=group, events=events, properties=properties)
            if not isinstance(result, dict) or not isinstance(result.get("rows"), list) or result.get("error"):
                if read(path) == pending:
                    await asyncio.to_thread(write, ready, {"error": "Could not save the outgoing harness's final input."})
                return None
        if read(path) != pending:
            return None
        await asyncio.to_thread(write, ready, {"id": switch_id})
    elif (read(ready) or {}).get("id") != switch_id:
        return None
    return Answer(409, {"type": "error", "error": {"type": "invalid_request_error",
                                                       "message": "Lighthouse is changing this agent's harness."}})
