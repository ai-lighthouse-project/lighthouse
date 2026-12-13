"""Fixed data channels for a move between two clients when only one can dial."""

import argparse
import fcntl
import json
import os
import select
import socket
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from galaxia.core import home as homes
from galaxia.core.clients import supervisor as sv
from galaxia.core.db import copy, write_gate
from galaxia.core.link import channels, link

from . import kinds

PREFIX = "server-client-link-"
SERVICES = ("db", "log", "router", "control", "handoff")
FOLDERS = {"db": homes.db_socket, "log": homes.log_socket, "router": homes.router_socket,
           "control": write_gate.probe_socket, "handoff": write_gate.export_socket}


def identifier(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 32 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("invalid client move link identity")
    return value


def _read(folder: str, filename: str) -> dict[str, Any]:
    try:
        return json.loads(Path(folder, filename).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def pair_file(pair: dict[str, Any]) -> str:
    return PREFIX + identifier(pair["id"]) + ".json"


def _side(pair: dict[str, Any], folder: str) -> tuple[dict[str, Any], dict[str, Any]]:
    peers = pair["anchor"], pair["peer"]
    for side, other in (peers, peers[::-1]):
        if side["folder"] == folder and os.path.realpath(homes.data(side["home"])) == folder:
            if (_read(side["home"], homes.ID_FILE).get("id") == side["copy"]
                    and side["copy"] != other["copy"]):
                return side, other
    raise ValueError("the move link belongs to different client identities")


def route_for(plan: dict[str, Any]) -> dict[str, Any]:
    return {"move": plan["move"], "prior": plan["prior"], "source": plan["former_copy"],
            "target": plan["destination_copy"]}


def stage(folder: str, pair: dict[str, Any], plan: dict[str, Any], *, dialing: bool) -> None:
    """Bind a move to the local identity and this exact configured connection."""
    local, other = _side(pair, folder)
    route = route_for(plan)
    ids = {local["copy"], other["copy"]}
    if ids != {route["source"], route["target"]} or local != pair["anchor" if dialing else "peer"]:
        raise ValueError("the move does not match the configured link")
    if ((pair["anchor"] if route["source"] == pair["anchor"]["copy"] else pair["peer"])["folder"] != plan["source"]
            or (pair["anchor"] if route["target"] == pair["anchor"]["copy"] else pair["peer"])["folder"]
            != plan["destination"]):
        raise ValueError("the move names different data folders")
    role = copy.role(folder)
    phase, epoch, target, previous = write_gate._state(folder)
    if local["copy"] == route["source"]:
        if not homes.is_server(folder) or (phase, epoch) not in (
                ("open", route["prior"]), ("paused", route["move"]), ("fenced", route["move"])):
            raise ValueError("the move link does not match the current authority")
        if phase in ("paused", "fenced") and previous != route["prior"]:
            raise ValueError("the move link names a stale writer epoch")
        if phase == "fenced" and target != other["copy"]:
            raise ValueError("the move link names a different fenced destination")
    elif not role or (role["copy"], role["server"]) != (local["copy"], other["folder"]) or role.get("standby"):
        raise ValueError("the move link does not match the destination copy")
    old = _read(folder, pair_file(pair))
    if old and old != pair:
        raise ValueError("a different link already uses this identity")
    filename = _route_name(pair, route["move"])
    staged = _read(folder, filename)
    if staged and staged != route:
        raise ValueError("a different route already uses this move ID")
    write_gate.save_json(folder, pair_file(pair), pair)
    write_gate.save_json(folder, filename, route)
    if local["copy"] == route["target"]:
        write_gate.save_json(folder, _incoming_name(pair), route)


def _route_name(pair: dict[str, Any], move: str) -> str:
    return PREFIX + identifier(pair["id"]) + "-" + identifier(move) + ".json"


def _incoming_name(pair: dict[str, Any]) -> str:
    return PREFIX + identifier(pair["id"]) + "-incoming.json"


def check_plan(folder: str, pair: dict[str, Any], plan: dict[str, Any]) -> None:
    _side(pair, folder)
    if (_read(folder, pair_file(pair)) != pair
            or _read(folder, _route_name(pair, plan["move"])) != route_for(plan)):
        raise ValueError("the configured link did not acknowledge this move")


def sockets(folder: str, pair: dict[str, Any]) -> dict[str, str]:
    base = "upstream/m" + identifier(pair["id"])[:12]
    suffixes = {"db": "d", "log": "l", "router": "r", "control": "c", "handoff": "h", "ready": "o"}
    return {name: homes.socket_path(folder, f"{base}{suffix}.sock") for name, suffix in suffixes.items()}


def serve_channel(folder: str, pair: dict[str, Any], request: Any) -> tuple[socket.socket, bool]:
    """Admit only channels for the saved pair and the appropriate writer epoch."""
    if (not isinstance(request, dict) or set(request) != {"service", "pair", "move"}
            or request["pair"] != pair["id"] or request["service"] not in SERVICES
            or _read(folder, pair_file(pair)) != pair):
        raise OSError("unknown move link channel")
    service = request["service"]
    try:
        move = identifier(request["move"])
    except ValueError as exc:
        raise OSError(str(exc)) from None
    local, other = _side(pair, folder)
    route = _read(folder, _route_name(pair, move))
    phase, epoch, target, previous = write_gate._state(folder)
    if service == "handoff":
        allowed = (route.get("source"), route.get("target"), route.get("move"), route.get("prior")) == (
            local["copy"], other["copy"], move, previous) and (phase, epoch, target) == ("fenced", move, other["copy"])
        plan = write_gate.client_plan(folder)
        allowed = allowed and plan.get("move") == move and route == route_for(plan)
    else:
        allowed = (route.get("source"), route.get("target"), route.get("move")) == (other["copy"], local["copy"], move)
        allowed = allowed and ((phase, epoch) == ("open", move) or (phase == "paused" and previous == move))
    if not allowed or not homes.is_server(folder):
        raise OSError("the move link does not match the data server's authority")
    path = FOLDERS[service](folder)
    if service == "router":
        from galaxia.core.router import bound_socket
        return bound_socket.connect(path, other["copy"])
    return channels.connect({"path": path})


def _carry(folder: str, pair: dict[str, Any], mux: Any) -> list[link.Listener]:
    paths = sockets(folder, pair)

    def admit(conn: socket.socket, name: str) -> None:
        if name == "ready":
            conn.sendall(b"ready\n")
            conn.close()
            return
        phase, move = write_gate.read_state(folder)
        if name == "handoff":
            move = _read(folder, _incoming_name(pair)).get("move", "")
        elif phase != "fenced":
            raise OSError("only the fenced former authority consumes the replacement's sockets")
        mux.channel(conn, {"service": name, "pair": pair["id"], "move": identifier(move)})

    made = []
    try:
        for name, path in paths.items():
            parent = os.path.dirname(path)
            os.makedirs(parent, mode=0o700, exist_ok=True)
            made.append(link.Listener(path, lambda conn, service=name: admit(conn, service), name=f"move-{name}"))
    except BaseException:
        for listener in made:
            listener.close()
        raise
    return made


def _run(folder: str, pair: dict[str, Any], rfd: int, wfd: int, *, dial: bool) -> None:
    mux = channels.Mux(rfd, wfd, opener=lambda request: serve_channel(folder, pair, request),
                       first=1 if dial else 2, name="server-move")
    listeners = _carry(folder, pair, mux)
    try:
        if not dial:
            os.write(wfd, b"ready\n")
        mux.run()
    finally:
        for listener in listeners:
            listener.close()


def accept(home: str) -> None:
    folder = os.path.realpath(homes.data(home))
    raw = sys.stdin.buffer.readline(64 * 1024)
    pair = json.loads(raw)
    local, _ = _side(pair, folder)
    if local != pair["peer"] or local["home"] != home or _read(folder, pair_file(pair)) != pair:
        raise ValueError("the configured client link did not acknowledge this identity")
    with open(Path(folder, pair_file(pair) + ".lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _run(folder, pair, sys.stdin.fileno(), sys.stdout.fileno(), dial=False)


def dial(folder: str, pair: dict[str, Any]) -> None:
    local, peer = _side(pair, folder)
    if local != pair["anchor"] or _read(folder, pair_file(pair)) != pair:
        raise ValueError("only the configured source can dial this move link")
    command = 'set -eu\ncd "$1"\nexec .venv/bin/python -m galaxia.core.machines.move_link --accept "$2"\n'
    argv = kinds.there(kinds.transport_of(pair["reach"]), ["sh", "-c", command, "sh", peer["code"], peer["home"]])
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, cwd=folder) as process:
        assert process.stdin is not None and process.stdout is not None
        try:
            process.stdin.write(json.dumps(pair).encode() + b"\n")
            if (not select.select([process.stdout], [], [], write_gate.HOLD)[0]
                    or process.stdout.readline(64) != b"ready\n"):
                raise OSError("the configured peer did not acknowledge the move link")
            _run(folder, pair, process.stdout.fileno(), process.stdin.fileno(), dial=True)
        finally:
            if process.poll() is None:
                process.terminate()


def job(folder: str, pair: dict[str, Any]) -> dict[str, Any]:
    checkout = str(Path(__file__).resolve().parents[3])
    return {"name": PREFIX + pair["id"], "argv": [sys.executable, "-m", __name__, folder, pair["id"]],
            "cwd": folder, "env": {"PYTHONPATH": checkout}, "output": "log",
            "log": os.path.join(homes.logs(folder), PREFIX + pair["id"] + ".log"), "restart": "always"}


def ensure(folder: str, supervisor: Any, pair: dict[str, Any], *, wait: bool = True) -> None:
    spec = job(folder, pair)
    if not any(p["name"] == spec["name"] and p["state"] != "exited" for p in supervisor.list()):
        supervisor.start(spec)
    if not wait:
        return
    path = sockets(folder, pair)["ready"]
    deadline = time.monotonic() + write_gate.HOLD
    while time.monotonic() < deadline:
        try:
            with socket.socket(socket.AF_UNIX) as conn:
                conn.settimeout(0.5)
                conn.connect(path)
                if conn.recv(16) == b"ready\n":
                    return
        except OSError:
            pass
        time.sleep(0.05)
    raise OSError("the configured client move link did not reconnect")


def restore(folder: str, supervisor: Any) -> None:
    from . import remote

    plan = write_gate.client_plan(folder)
    routes = [plan.get("former", {}), *remote.kept(folder).values()]
    for route in routes:
        pair = route.get("move_link")
        if pair and pair["anchor"]["folder"] == folder:
            ensure(folder, supervisor, pair, wait=False)


def discard(folder: str, pair: dict[str, Any]) -> None:
    """Remove the dialer's preparation only before the source has fenced."""
    if sv.running(folder):
        with closing(sv.connect(folder)) as supervisor:
            name = job(folder, pair)["name"]
            if any(proc["name"] == name and proc["state"] != "exited" for proc in supervisor.list()):
                supervisor.stop(name)
                supervisor.wait(name, 10)
    Path(folder, pair_file(pair)).unlink(missing_ok=True)
    Path(folder, _route_name(pair, pair["id"])).unlink(missing_ok=True)
    write_gate.sync_directory(folder)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--accept", action="store_true")
    parser.add_argument("home")
    parser.add_argument("pair", nargs="?")
    args = parser.parse_args()
    if args.accept:
        accept(args.home)
    else:
        folder = os.path.realpath(args.home)
        dial(folder, _read(folder, PREFIX + identifier(args.pair) + ".json"))


if __name__ == "__main__":
    main()
