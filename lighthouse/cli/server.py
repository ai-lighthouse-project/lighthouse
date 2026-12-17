"""`lighthouse server start | stop | status [--folder F]`, `lighthouse server split [--to F]` and `lighthouse server join` (DESIGN.md,
step 42: the home split), `lighthouse server add <folder>` (step 43, I6), and (step 45, R4) `lighthouse server add <home there>
--on <machine> --groups g1,g2 | --whole`, `lighthouse server remove <name> [--purge]` and `lighthouse server update <name>
[--full]` -- a server's Lighthouse instances on other machines (lighthouse/core/machines/remote.py) -- a split home's server:
the folder that holds the home's data (log.db, lighthouse.db, agents/agents.db, agents/context.db; marked by role.json:
core/home.py's `is_server`), run by a supervisor of its own (lighthouse/core/supervisor/, started as `lighthouse start`
starts a home's) with the server's services alone -- the log service, whose process serves the database service too
(step 38), and db-watch (supervised.py's `server_declared`) -- each run with --home <the folder>. F: the server's
folder; by default the home's data folder, where the home is an instance (its data.json: core/home.py's `data`); a
whole home has none. The instance's own services -- machines, agents, context, web, and the agents' terminals -- are
its own supervisor's: `lighthouse start` on it starts its server first, and `lighthouse stop --all` leaves the server
running. `split` makes a whole home an instance, its data moved to a server's folder beside it (F: <home>-server by
default), and `join` makes it whole again -- while what runs there goes on (split.py, with `Live` below).

    folder_of(home, given)  the server's folder the command acts on (above); ServerError where there is none, or the
                            folder is not marked as a server's
    start(folder)           its supervisor started unless it runs, then its services, each unless it runs
                            (core/services' `start_all`) -> their Ensured; ServerError: no server's folder, or its
                            supervisor did not start. (Step 45, R1) Its machines service among them while its
                            machines.json lists a Lighthouse instance on another machine; one running when it lists none
                            any more is stopped
    ensure(folder)          `start`, said: whether every service of it answers -- what `lighthouse start` and `lighthouse
                            restart` on an instance call first (supervised.py's `log_service`)
    stop(folder)            its supervisor ended, and its services with it -> whether it ended within STOP_WAIT (True
                            where none ran). An instance's agents go on running; what they write to the log meanwhile is
                            tried again for a while, then refused (lighthouse/core/log/writer.py)
    runs(folder)            whether its supervisor runs and its log service answers
    connected(folder)       (a `with`) its supervisor's client and the environment its services run in, the supervisor
                            started where it does not run: what restarts an instance's log service or db-watch there
                            (supervised.py's `restart`)
    lines(folder)           what runs there, for a terminal: `lighthouse server status`, and `lighthouse status` on an
                            instance
    serving(folder, but)    (step 43, I6) the Lighthouse instances connected to the server's router now, but `but` (an
                            instance's id): [{id, name, home}] -- what `stop` will not leave without their data
                            unless forced; [] where no router answers
    add(folder, server, port, start)   (step 43, I6) another instance of the server: a new folder whose data.json names
                            it, started (`lighthouse --home <it> start`) where `start`, on `port` (else the first free
                            from 4200); its settings come from the server at its first start (I4), its harness ports
                            the first free ones -> its folder
    remote(folder, start)   (step 45, R4) the server's instances on other machines (core/machines/remote.py's Remote),
                            the server's services ensured as their lists change (`start`: started where they don't
                            run -- an instance there reaches the server through them; else only where they run).
                            `add --on <machine>`: one made there -- its code copied, installed and built in a folder of
                            its own, its home made with its data folder a copy of the server's, its link listed in the
                            server's machines.json and its copy, with what it holds (--groups or --whole: one said,
                            never assumed), in its copies.json, then started; `remove`: stopped there and taken off
                            both lists (--purge: its folders there removed too); `update`: brought to this checkout's
                            code, what changed restarted (--full: a supervisor's change, every agent of it ending);
                            `status` names each, its machine, its link up or down and what it holds
    Live                    what `lighthouse server split | join` (split.py, step 42's part D: its Live) asks of what runs,
                            through the supervisors: runs(home), stop_data(folder), start_data(folder),
                            restart_instance(home)
    main(argv)              the command"""

import argparse
import contextlib
import json
import os
import sys
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

from lighthouse.core import home as homes
from lighthouse.core.machines.starts import move_step

STANDBY_SERVICE = "server-standby"
STOP_WAIT = 60.0            # how long its supervisor's end is waited for (`stop`)
#: the words `lines` says a service by, by its kind (as `lighthouse status` says them: platform.py)
WORDS = {"log_service": "log service", "machines": "machines"}


# A move's state as the machines service reads it too (lighthouse/core/machines/server_moves.py): named here as before.
from lighthouse.core.machines.server_moves import (  # noqa: E402,F401
    RETURN_DESTINATION, ServerError, _switch_lock, incoming_source, local_return_plan, moved_source, return_status,
    returned_source,
)


def say(text: str) -> None:
    print(f"lighthouse: {text}", file=sys.stderr, flush=True)


def folder_of(home: str, given: Optional[str] = None) -> str:
    """The server's folder (module doc): `given`, made absolute -- else the home's data folder, where the home is an
    instance. ServerError: none given and the home whole, or a folder not marked as a server's."""
    if given:
        folder = os.path.abspath(os.path.expanduser(given))
    elif homes.is_instance(home):
        folder = homes.data(home)
    else:
        raise ServerError(f"{home} is whole (no data.json): its data and its log service are its own (lighthouse start, "
                          "lighthouse status); name a server's folder with --folder")
    _check(folder)
    return folder


def _check(folder: str) -> None:
    """ServerError where `folder` is not marked as a server's (role.json): never a home's supervisor stopped, or a
    server's services started in a home, by a folder misnamed."""
    if not homes.is_server(folder):
        raise ServerError(f"{folder} is no server's folder (no role.json saying so): `lighthouse server split` makes one "
                          "of a home's data")


@contextlib.contextmanager
def connected(folder: str) -> Iterator[Tuple[Any, Dict[str, str]]]:
    """(module doc) The server's supervisor's client, and the environment its services run in (`lighthouse start`'s, its
    home the folder) -- the supervisor started first where it does not run. ServerError: no server's folder, or its
    supervisor did not start."""
    _check(folder)
    with _data_supervisor(folder) as running:
        yield running


@contextlib.contextmanager
def _data_supervisor(folder: str) -> Iterator[Tuple[Any, Dict[str, str]]]:
    from lighthouse.core.clients import supervisor as sv
    from . import supervised

    env = supervised._env(folder)
    if sv.running(folder) is None:
        try:
            sv.start(folder, env=env)
        except RuntimeError as exc:
            raise ServerError(f"the server's supervisor did not start: {exc}") from None
    client = sv.connect(folder)
    try:
        yield client, env
    finally:
        client.close()


def start(folder: str) -> List[Any]:
    """The server running (module doc): its supervisor, unless it runs, then its services in the order of their needs,
    each unless it runs, from the folder -> each one's Ensured (core/services')."""
    with connected(folder) as (client, env):
        return _start_services(folder, client, env)


def _start_services(folder: str, client: Any, env: Dict[str, str]) -> List[Any]:
    from lighthouse.core import services
    from lighthouse.core.machines import endpoints, move_link, service as machines
    from . import supervised

    listed = supervised.declared(folder)
    returned = endpoints.return_route(folder)
    if homes.is_server(folder) and returned is not None and returned["destination"] == folder:
        if not any(item.name == machines.SERVER_NAME for item in listed):
            listed.append(machines.server_declared())
    got = services.start_all(listed, folder, client, env, folder)
    move_link.restore(folder, client)
    if machines.SERVER_NAME not in {s.name for s in listed} \
            and any(p["name"] == machines.SERVER_NAME and p["state"] != "exited" for p in client.list()):
        services.stop(machines.server_declared(), client)
        say(f"the server at {folder}: stopped its machines service -- it lists no Lighthouse instance on another "
            "machine now")
    return got


def ensure(folder: str) -> bool:
    """`start`, said: what it started (and where), and what does not answer -> whether every service answers."""
    try:
        got = start(folder)
    except ServerError as exc:
        say(str(exc))
        return False
    return _report_start(folder, got)


def _report_start(folder: str, got: List[Any]) -> bool:
    from lighthouse.core.clients import supervisor as sv

    for e in got:
        if not e.answers:
            say(e.said)
    started = [e.service for e in got if e.started]
    if started:
        say(f"the server at {folder}: started {', '.join(started)} (its supervisor pid {sv.running(folder)})")
    return all(e.answers for e in got)


def run_foreground(folder: str) -> int:
    """Keep the data supervisor attached to a service manager's process."""
    import signal
    import subprocess

    from lighthouse.core.clients import supervisor as sv
    from . import supervised

    _check(folder)
    if sv.running(folder) is not None:
        raise ServerError(f"the data supervisor for {folder} already runs")
    stopping = False

    def request_stop(_number: int, _frame: Any) -> None:
        nonlocal stopping
        stopping = True

    handlers = {number: signal.signal(number, request_stop) for number in (signal.SIGTERM, signal.SIGINT)}
    try:
        env = supervised._env(folder)
        proc = sv.start(folder, watch_stdin=True, env=env)
        try:
            if sv.running(folder) != proc.pid:
                raise ServerError(f"the data supervisor for {folder} was started by another process")
            if stopping:
                return 0
            with contextlib.closing(sv.connect(folder)) as client:
                if not _report_start(folder, _start_services(folder, client, env)):
                    return 1
            while not stopping:
                try:
                    proc.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    continue
                if not stopping:
                    say(f"the data supervisor for {folder} exited (status {proc.returncode})")
                    return 1
            return 0
        finally:
            if proc.stdin is not None:
                proc.stdin.close()
            try:
                proc.wait(timeout=STOP_WAIT)
            except subprocess.TimeoutExpired:
                raise ServerError(f"the data supervisor for {folder} did not stop in {STOP_WAIT:g} s") from None
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)


def stop(folder: str, wait: float = STOP_WAIT) -> bool:
    """The server's supervisor ended -- its services stopped with it (module doc) -> whether it ended within `wait`;
    True where none ran. ServerError: no server's folder."""
    from lighthouse.core.clients import supervisor as sv
    _check(folder)
    if sv.running(folder) is None:
        return True
    client = sv.connect(folder)
    try:
        client.shutdown()
    except sv.Gone:
        pass                                        # (it ended meanwhile)
    finally:
        client.close()
    end = time.time() + wait
    while sv.running(folder) is not None and time.time() < end:
        time.sleep(0.1)
    return sv.running(folder) is None


def runs(folder: str) -> bool:
    """Whether the server's supervisor runs and its log service answers."""
    from lighthouse.core import services
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.log import service as log
    return sv.running(folder) is not None and services.answers(log.declared(), folder)


def lines(folder: str) -> List[str]:
    """What runs at the server's folder, for a terminal: the folder and its supervisor, then each of its services (as
    `lighthouse status` says a home's: "absent" where it does not run)."""
    from . import supervised
    if moved_source(folder):
        return moved_status(folder)[1]
    held = supervised.status(folder)
    if held is None:
        copy_of = _copy_of(folder)
        if copy_of is not None:                     # (step 45, R3: `server start` refuses a copy's folder)
            return [f"server:        {folder}  (a copy of {copy_of}'s data: its copy service is the home's own log, "
                    f"which `lighthouse start` starts)"]
        return [f"server:        {folder}  (not running: lighthouse server start)"] + remote_lines(folder)
    out = [f"server:        {folder}  (supervisor pid {held['pid']})"]
    kind_of = {p["name"]: (p.get("labels") or {}).get("kind") for p in held["processes"]}
    for r in held["services"]:
        what = WORDS.get(kind_of.get(r.name) or "", r.name)
        line = f"  {what + ':':<16}{r.name}  " + (f"pid {r.pid}  {r.state}" if r.state != "absent" else "absent")
        line += f" (exit {r.code})" if r.state == "exited" else ""
        line += f"  restarted {r.restarts}x" if r.restarts else ""
        out.append(line)
    return out + remote_lines(folder)


def _copy_of(folder: str) -> Optional[str]:
    """The server whose data `folder` is a copy of (its role.json: step 45, R3), or None for any other folder."""
    try:
        with open(os.path.join(folder, homes.ROLE_FILE), encoding="utf-8") as fh:
            role = json.load(fh)
    except (OSError, ValueError):
        return None
    return str(role.get("server") or "?") if isinstance(role, dict) and role.get("role") == homes.COPY_ROLE else None


def remote_lines(folder: str) -> List[str]:
    """(step 45, R4) The server's instances on other machines, for a terminal: [] where it keeps none."""
    from lighthouse.core.machines import remote as remotes
    try:
        if not remotes.kept(folder):
            return []
        return remotes.lines(remotes.Remote(folder).status())
    except remotes.RemoteError as exc:
        return [f"  instances:     {exc}"]


class Live:
    """What a split or a join (split.py) asks of what runs, through the supervisors: a server's folder's own (`start`,
    `stop`), a whole home's log service and db-watch on the home's supervisor -- its agents going on -- and an
    instance's services that hold the databases' paths started again on the code on disk. A failure raises ServerError,
    in plain words."""

    def runs(self, home: str) -> bool:
        """Whether the home's supervisor runs."""
        from lighthouse.core.clients import supervisor as sv
        return sv.running(home) is not None

    def stop_data(self, folder: str) -> None:
        """The log service and db-watch stopped where they run: a server's folder's supervisor ended (`stop`); a whole
        home's, each stopped on the home's supervisor -- db-watch first, the log service committing what it holds --
        its agents and other services going on."""
        from lighthouse.core import services
        from lighthouse.core.clients import supervisor as sv
        from . import supervised
        if homes.is_server(folder):
            if not stop(folder):
                raise ServerError(f"the server's supervisor at {folder} did not end in {STOP_WAIT:g} s")
            return
        if sv.running(folder) is None:
            return
        client = sv.connect(folder)
        try:
            for service in reversed(supervised.server_declared()):
                services.stop(service, client)
        finally:
            client.close()

    def start_data(self, folder: str) -> None:
        """The log service and db-watch started: a server's folder's by its own supervisor (`start`), a whole home's on
        the home's supervisor where it runs. ServerError: one does not answer."""
        from lighthouse.core import services
        from lighthouse.core.clients import supervisor as sv
        from . import supervised
        if homes.is_server(folder):
            got = start(folder)
        elif sv.running(folder) is None:
            return
        else:
            client = sv.connect(folder)
            try:
                got = services.start_all(supervised.server_declared(), folder, client, supervised._env(folder), folder)
            finally:
                client.close()
        failed = [e.said for e in got if not e.answers]
        if failed:
            raise ServerError("; ".join(failed))

    def restart_instance(self, home: str) -> None:
        """The home's agent service, context service and platform -- those that run -- started again on the code on
        disk (supervised.py's `restart`: the agents go on, taken back as it starts), each reading its databases'
        paths anew. ServerError: one did not start again (what it said, said above)."""
        from lighthouse.core.clients import supervisor as sv
        from . import supervised
        if sv.running(home) is None:
            return
        client = sv.connect(home)
        try:
            running = {p["name"] for p in client.list() if p["state"] in ("running", "waiting")}
        finally:
            client.close()
        what = [name for name in ("agents", "context", supervised.WEB) if name in running]
        if what and supervised.restart(home, what, None, None, False) != 0:
            raise ServerError(f"{', '.join(what)}: not every one started again (said above)")


def serving(folder: str, but: Optional[str] = None) -> List[Dict[str, str]]:
    """(module doc) The instances connected to the server's router now, `but` left out."""
    from lighthouse.core.router import server as router
    from lighthouse.utils import rpc
    sock = homes.router_socket(folder)
    if not os.path.exists(sock):
        return []
    try:
        client = rpc.Client(sock, interface=router.interface(), timeout=5, reconnect=False, name="server-stop")
        try:
            got = client.call("instances", {}, timeout=5)
        finally:
            client.close()
    except rpc.Error:
        return []
    return [{"id": str(i.get("id")), "name": str(i.get("name") or i.get("id")), "home": str(i.get("home") or "")}
            for i in got.get("instances") or [] if i.get("connected") and str(i.get("id")) != (but or "")]


def _free_port(start: int = 4200, end: int = 4300) -> int:
    import socket
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise ServerError(f"no free port from {start} to {end - 1}: give one (--port)")


def add(folder: str, server: str, port: Optional[int] = None, start: bool = True) -> str:
    """(module doc) -> the new instance's folder."""
    import subprocess
    folder = os.path.abspath(os.path.expanduser(folder))
    if os.path.exists(folder) and os.listdir(folder):
        raise ServerError(f"{folder} is there already and not empty: give a new folder for the instance")
    if not homes.is_server(server):
        raise ServerError(f"{server} is not a server's folder")
    os.makedirs(folder, exist_ok=True)
    homes.point_data(folder, server)
    say(f"made the instance {os.path.basename(folder)} of {server} at {folder}")
    if not start:
        say(f"start it with: lighthouse --home {folder} start")
        return folder
    port = port or _free_port()
    argv = [sys.executable, "-m", "lighthouse.cli", "--home", folder, "start", "--port", str(port), "--no-open"]
    env = {k: v for k, v in os.environ.items() if k != "LIGHTHOUSE_HOME"}
    if subprocess.run(argv, env={**env, "LIGHTHOUSE_HOME": folder}).returncode != 0:
        raise ServerError(f"the instance at {folder} did not start: `lighthouse --home {folder} start` says why")
    return folder


class Instances:
    """(step 45) The server's agents.db's `instances` (step 43's I1), as removing an instance on another machine drops its
    row and puts it back where the stop is refused (core/machines/remote.py's Remote has no database code of its own):
    through the server's database service."""
    COLUMNS = ("id", "name", "home", "machine", "first_seen", "started_at")

    def __init__(self, folder: str):
        self.folder = folder

    def _conn(self) -> Any:
        from lighthouse.core import home as homes
        from lighthouse.core.db import client as dbc
        path = homes.agents_db(self.folder)
        if not os.path.exists(path):
            return None
        return dbc.connect(path, home=self.folder, isolation_level=None, name="agents.db")

    def drop(self, instance: str) -> Optional[Dict[str, Any]]:
        conn = self._conn()
        if conn is None:
            return None
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'instances'").fetchone():
                    return None
                row = conn.execute(f"SELECT {', '.join(self.COLUMNS)} FROM instances WHERE id = ?", (instance,)).fetchone()
                if row is not None:
                    conn.execute("DELETE FROM instances WHERE id = ?", (instance,))
            finally:
                conn.execute("COMMIT")
            return dict(zip(self.COLUMNS, row)) if row is not None else None
        finally:
            conn.close()

    def left(self, instance: str) -> Tuple[int, int]:
        """(step 45) What a removed instance leaves in the list: its agents (sessions it started) and its app windows
        still open (opened by it -- app_opened's `lighthouse` -- and not closed since), each closed or discarded from any
        instance from then on -> (agents, app windows); (0, 0) where they can't be read."""
        from lighthouse.core import home as homes
        from lighthouse.core.db import client as dbc
        agents = apps = 0
        for path, sql in (
                (homes.agents_db(self.folder), "SELECT count(*) FROM sessions WHERE instance = ?"),
                (homes.log_db(self.folder),
                 "SELECT count(DISTINCT o.p_instance) FROM events o WHERE ifnull(o.p_channel, '') = '' AND "
                 "o.event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'app_opened') AND "
                 "json_extract(o.payload_json, '$.lighthouse') = ?1 AND NOT EXISTS (SELECT 1 FROM events c WHERE "
                 "ifnull(c.p_channel, '') = '' AND c.event_type_id = (SELECT event_type_id FROM event_types WHERE "
                 "name = 'app_closed') AND c.p_instance = o.p_instance AND c.row_id > o.row_id)")):
            if not os.path.exists(path):
                continue
            conn = dbc.connect(path, read_only=True, home=self.folder, name=os.path.basename(path))
            try:
                n = conn.execute(sql, (instance,)).fetchone()[0]
            except Exception:  # noqa: BLE001 - not read: said as none
                n = 0
            finally:
                conn.close()
            if path.endswith("agents.db"):
                agents = n
            else:
                apps = n
        return agents, apps

    def put(self, row: Dict[str, Any]) -> None:
        conn = self._conn()
        if conn is None:
            return
        try:
            conn.execute(f"INSERT OR IGNORE INTO instances ({', '.join(self.COLUMNS)}) VALUES "
                         f"({', '.join('?' * len(self.COLUMNS))})", [row.get(k) for k in self.COLUMNS])
        finally:
            conn.close()


def remote(folder: str, start: bool = True) -> Any:
    """(module doc) The server's instances on other machines, their steps said on this terminal."""
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.machines import remote as remotes

    def ensured() -> bool:
        if not start and sv.running(folder) is None:
            return True
        return ensure(folder)
    return remotes.Remote(folder, ensure=ensured, instances=Instances(folder), said=remotes.Said(on_step=move_step))


def start_standby(home: str) -> None:
    """Keep a whole copy under its supervisor while the source remains writable."""
    from lighthouse.core import services
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.db import write_gate
    from . import supervised

    if not homes.copied(home) or write_gate.read_state(homes.data(home))[0] == "staged":
        raise ServerError("the standby must have a copy role and no promotion in progress")
    if any(os.path.exists(path) for path in (homes.db_socket(home), homes.log_socket(home))):
        raise ServerError("the standby already has a data service")
    declared = services.Service(STANDBY_SERVICE, "lighthouse.core.db.copy", "", args=("--standby",), answers="none")
    env = supervised._env(home)
    if sv.running(home) is None:
        sv.start(home, env=env)
    with contextlib.closing(sv.connect(home)) as client:
        started = services.ensure(declared, home, client, env, home)
        if not started.answers:
            raise ServerError(started.said)


def promote_standby(home: str, move: str, copy_id: str, former_home: str, *, export_socket: str = "",
                    returning: bool = False) -> str:
    """Make a caught-up standby writable using the fenced source's export socket."""
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.machines import endpoints

    data = homes.data(home)
    if write_gate.read_state(data) == ("open", move) and homes.is_server(data):
        if returning:
            endpoints.release_outgoing_data(data)
        else:
            endpoints.release_copy_router(data)
        return data
    with write_gate.connect(home, socket=export_socket or write_gate.upstream_export_socket(home)) as source:
        destination = source.call("target", {"move": move})
        role = copy.role(data)
        if role is not None and role["copy"] != destination:
            raise ServerError("the source is fenced for a different replica")
        if not server_move.caught_up(home, source.call("checkpoints", {"move": move})):
            raise ServerError("the destination does not have all four frozen source positions")
        # A prepared standby has its own replication supervisor. A former
        # server already has a running replica on the data supervisor.
        reusing = returning or moved_source(data)
        owner = data if reusing else home
        service_name = copy.NAME if reusing else STANDBY_SERVICE
        if sv.running(owner) is not None:
            with contextlib.closing(sv.connect(owner)) as client:
                process = next((p for p in client.list() if p["name"] == service_name), None)
                if process is not None and process["state"] != "exited":
                    client.stop(service_name)
                    if client.wait(service_name, 20.0) is None:
                        raise ServerError("standby replication did not stop")
        result = server_move.promote(source, home, move, former=(copy_id, former_home))
        if returning:
            endpoints.release_outgoing_data(data)
        else:
            endpoints.release_copy_router(data)
        return result


def stage_source_route(folder: str, machine: str, sockets: Dict[str, str]) -> None:
    from lighthouse.core.machines import endpoints

    _check(folder)
    endpoints.save_data_route(folder, machine, sockets)
    with _data_supervisor(folder) as (client, env):
        _ensure_source_route(folder, client, env)


def moved_status(folder: str) -> Tuple[bool, List[str]]:
    """Identify the current server and report the former source's replication progress."""
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.machines import endpoints, remote
    from lighthouse.utils import rpc

    role = copy.role(folder)
    if role is None:
        raise ServerError("the local replica has no copy role")
    phase, move = write_gate.read_state(folder)
    records = remote.kept(folder)
    destination = next((row["machine"] for row in records.values() if row.get("copy") == move), "")
    server = f"{destination}: {role['server']}" if destination else str(role["server"])
    out = [f"server:        {server}", f"local replica: {folder}"]
    if phase != "fenced":
        return False, [*out, "  the former source has no matching fence"]
    path = endpoints.data_socket_paths(folder)["control"]
    try:
        with rpc.Client(path, interface=write_gate.NAME, version="1.0", timeout=1, connect_wait=0.3) as connection:
            remote_state = connection.call("status")
            if remote_state["phase"] == "open" and remote_state["move"] != move:
                return False, [*out, "  link:          the server is open for a different move"]
            try:
                local_positions = copy.standby_positions(folder)
                remote_positions = connection.call("replica_positions", {"copy": role["copy"]})
            except (OSError, rpc.Error) as exc:
                lag = [f"  replication:   positions unavailable ({exc})"]
            else:
                lag = []
                if server_move.matches(local_positions, remote_positions):
                    lag.append("  replication:   caught up at the time of the check")
                else:
                    for rel, local in local_positions.items():
                        upstream = remote_positions[rel]
                        if local is None:
                            lag.append(f"  {rel}: no whole copy position yet")
                        elif any(local[key] != upstream[key] for key in ("seq", "events", "schema")):
                            info = f"change position {local['seq']} / {upstream['seq']}"
                            if rel == homes.LOG_DB:
                                info += f", last event row {local['events']} / {upstream['events']}"
                            if local["schema"] != upstream["schema"]:
                                info += f", schema version {local['schema']} / {upstream['schema']}"
                            lag.append(f"  {rel}: {info}")
    except (OSError, rpc.Error):
        return False, [*out, "  link:          unavailable"]
    out.append(f"  link:          connected (remote server writes {remote_state['phase']})")
    local_ready = rpc.ping(homes.db_socket(folder), timeout=0.3) is not None
    out.append("  local copy:    " + ("serving" if local_ready else "not serving"))
    return local_ready and remote_state["phase"] == "open", [*out, *lag]


def start_moved_server(folder: str) -> bool:
    """Restart the moved authority, then bring up the local replica."""
    from lighthouse.core.db import copy, write_gate
    from lighthouse.core.machines import remote as remotes

    with _switch_lock(folder):
        if returned_source(folder):
            return ensure_moved_source(folder)
        role = copy.role(folder)
        phase, move = write_gate.read_state(folder)
        record = next((row for row in remotes.kept(folder).values() if row.get("copy") == move), None)
        if phase != "fenced" or role is None or role.get("copy") != f"former-{move}" or record is None:
            raise ServerError("the local replica has no matching server move")
        try:
            remotes.Remote(folder).start_moved_server(record, str(role["server"]), move)
        except remotes.RemoteError as exc:
            raise ServerError(str(exc)) from None
        return ensure_moved_source(folder)


def _ensure_source_route(folder: str, client: Any, env: Dict[str, str]) -> None:
    from lighthouse.core import services
    from lighthouse.core.db import write_gate
    from lighthouse.core.machines import endpoints
    from lighthouse.core.machines.service import server_declared

    route = endpoints.data_route(folder)
    if route is None:
        raise ServerError("the outgoing server route has not been staged")
    machine = services.ensure(server_declared(), folder, client, env, folder)
    if not machine.answers:
        raise ServerError(machine.said)
    running = next((p for p in client.list() if p["name"] == endpoints.DATA_JOB), None)
    if running is None or running["state"] == "exited":
        client.start(endpoints.data_job(folder, homes.machine_socket(folder, route["machine"]), route["sockets"]))
    deadline = time.monotonic() + write_gate.HOLD
    while not all(os.path.exists(path) for path in endpoints.data_socket_paths(folder).values()):
        if time.monotonic() >= deadline:
            raise ServerError("the outgoing server sockets did not start")
        time.sleep(0.05)


def ensure_moved_source(folder: str, restart: bool = False) -> bool:
    """Restore the moved server's local sockets and replica at startup."""
    from lighthouse.core import services
    from lighthouse.core.db import copy, write_gate
    from lighthouse.core.machines import endpoints, move_link
    from lighthouse.utils import rpc

    try:
        with _data_supervisor(folder) as (client, env):
            if not incoming_source(folder) and not returned_source(folder):
                _ensure_source_route(folder, client, env)
            plan = write_gate.client_plan(folder)
            pair = plan.get("former", {}).get("move_link") if incoming_source(folder) else None
            if pair:
                move_link.restore(folder, client)
            endpoints.activate_data(folder, move_link.sockets(folder, pair) if pair else None)
            service = services.restart if restart else services.ensure
            ready = service(copy.declared(), folder, client, env, folder, wait=write_gate.HOLD)
            if not ready.answers:
                raise ServerError(ready.said)
    except (OSError, ValueError, rpc.Error, ServerError) as exc:
        say(str(exc))
        return False
    return True


def reconnect_source(folder: str, destination: str, copy_id: str, move: str, positions: Dict[str, Any]) -> None:
    """Replace the fenced source's listeners with a local copy and the new router link.

    The outgoing endpoints must already run under this folder's supervisor.
    Keep that supervisor alive and stop only the source's router and data services.
    """
    from lighthouse.core import services
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.machines import endpoints
    from . import supervised

    if write_gate.read_state(folder) != ("fenced", move):
        raise ServerError("the old server must be fenced for this move")
    paths = endpoints.data_socket_paths(folder)
    with _data_supervisor(folder) as (client, env):
        _ensure_source_route(folder, client, env)
        with write_gate.connect(folder, socket=paths["control"]) as replacement:
            status = replacement.call("status")
            if (status["phase"], status["move"]) != ("open", move):
                raise ServerError("the replacement server is not open for this move")
            replacement.call("require_copy", {"copy": copy_id, "folder": destination})
            if homes.is_server(folder):
                for declared in [supervised.router_declared(), *reversed(supervised.server_declared())]:
                    services.stop(declared, client)
            role = copy.role(folder)
            if role is None or (role.get("server"), role.get("copy")) != (destination, copy_id):
                server_move.reuse_as_copy(folder, replacement, destination, copy_id, move, positions)
            endpoints.activate_data(folder)
            ready = services.ensure(copy.declared(), folder, client, env, folder, wait=write_gate.HOLD)
            if not ready.answers:
                raise ServerError(ready.said)


def switch_to_local(folder: str) -> None:
    """Promote the existing local whole copy, then reconnect the former authority."""
    import uuid

    from . import server_link_return

    from lighthouse.core import services
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.machines import endpoints, remote as remotes, service

    if forward := server_link_return.forward_plan(folder):
        server_link_return.switch(folder, forward)
        return

    with _switch_lock(folder):
        plan = local_return_plan(folder)
        if returned_source(folder):
            raise ServerError("this client has no prepared route for a server move")
        if plan is not None and plan.get("complete") and homes.is_server(folder):
            return
        if plan is None and not moved_source(folder):
            raise ServerError("this client has no former server replica to promote")
        role = copy.role(folder)
        prior = plan["prior"] if plan is not None else write_gate.read_state(folder)[1]
        operation = remotes.Remote(folder)
        record = next((row for row in remotes.kept(folder).values() if row.get("copy") == prior), None)
        outgoing = endpoints.data_route(folder)
        if record is None or outgoing is None:
            raise ServerError("the route to the current server's machine is missing")
        with _data_supervisor(folder) as (supervisor, env):
            _ensure_source_route(folder, supervisor, env)
            paths = endpoints.data_socket_paths(folder)
            # This return uses the already configured, outgoing link to the current server.
            export = homes.socket_path(folder, "return-connection.sock")
            if plan is None:
                assert role is not None
                with write_gate.connect(folder, socket=paths["control"]) as source:
                    state = source.call("status")
                    if (state["phase"], state["move"]) != ("open", prior):
                        raise ServerError("the current server is not authoritative for the expected move")
                    source.call("require_copy", {"copy": role["copy"], "folder": role["server"]})
                    copies = source.call("return_copies", {"copy": role["copy"], "move": prior})
                    if copies:
                        raise ServerError("these replicas need a route to this client before returning: "
                                          + ", ".join(sorted(copies)))
                plan = {"prior": prior, "move": uuid.uuid4().hex, "link": outgoing["machine"],
                        "copy": str(record["copy"]), "source": str(role["server"]), "destination": folder}
                endpoints.save_return_route(folder, plan)
            move = plan["move"]
            if write_gate.read_state(folder) != ("open", move):
                move_step("Preparing the route to this client")
                operation.return_source(record, plan, "stage")
                if write_gate.read_state(folder) != ("staged", move):
                    move_step("Pausing source writes and syncing the final changes")
                    assert role is not None
                    with write_gate.connect(folder, socket=paths["control"]) as source:
                        server_move.fence_source(source, role["copy"], plan["source"], move,
                                                 lambda: copy.standby_positions(folder))
                with open(os.path.join(folder, sv.RUN, sv.TOKEN), encoding="utf-8") as token_file:
                    token = token_file.read().strip()
                machine = homes.machine_socket(folder, plan["link"])
                listener = endpoints.Endpoint("return-export", export, write_gate.export_socket(plan["source"]),
                                              machine, token)
                try:
                    move_step("Starting the data server on this client")
                    promote_standby(folder, move, plan["copy"], plan["source"], export_socket=export, returning=True)
                finally:
                    listener.close()
            if not ensure(folder):
                raise ServerError("this client's data services did not start")
            with write_gate.connect(folder) as replacement:
                replacement.call("require_copy", {"copy": plan["copy"], "folder": folder})
            restarted = services.restart(service.server_declared(), folder, supervisor, env, folder)
            if not restarted.answers:
                raise ServerError(restarted.said)
            move_step("Reconnecting the former server")
            operation.return_source(record, plan, "finish")
            endpoints.save_return_route(folder, dict(plan, complete=True))


def abort_local_switch(folder: str) -> None:
    from . import server_link_return
    from lighthouse.core.db import write_gate
    from lighthouse.core.machines import endpoints

    if forward := server_link_return.forward_plan(folder):
        server_link_return.abort(folder, forward)
        return

    with _switch_lock(folder):
        plan = local_return_plan(folder)
        if plan is None or homes.is_server(folder):
            raise ServerError("there is no pending move to this client")
        with write_gate.connect(folder, socket=endpoints.data_socket_paths(folder)["control"]) as source:
            source.call("resume", {"move": plan["move"]})


def finish_return_source(folder: str, route: Dict[str, str]) -> None:
    """Turn the former authority (this server) into a replica, keeping its data supervisor."""
    import json

    from lighthouse.core import services
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.link.attach import _route_file
    from lighthouse.core.machines import endpoints
    from lighthouse.utils import rpc
    from . import supervised

    phase, move = write_gate.read_state(folder)
    if (phase, move) != ("fenced", route["move"]) or endpoints.return_route(folder) != route:
        raise ServerError("this server is not fenced for this return")
    with _data_supervisor(folder) as (client, env):
        role = copy.role(folder)
        if role is None:
            checkpoint = "server-return-positions.json"
            try:
                with open(os.path.join(folder, checkpoint), encoding="utf-8") as saved:
                    frozen = json.load(saved)
            except FileNotFoundError:
                frozen = {}
            if frozen.get("move") != move:
                with write_gate.connect(folder, socket=write_gate.export_socket(folder)) as previous:
                    positions = previous.call("checkpoints", {"move": move})
                frozen = {"move": move, "positions": positions}
                _route_file(folder, checkpoint, frozen)
            positions = frozen["positions"]
            route_control = endpoints.data_socket_paths(folder)["control"]
            if rpc.ping(route_control, timeout=write_gate.HOLD) is None:
                raise ServerError("the return route to the new server did not reconnect")
            for declared in [supervised.router_declared(), *reversed(supervised.server_declared())]:
                services.stop(declared, client)
            with write_gate.connect(folder, socket=route_control) as replacement:
                server_move.reuse_as_copy(folder, replacement, route["destination"], route["copy"], move, positions)
        else:
            if (role["server"], role["copy"]) != (route["destination"], route["copy"]):
                raise ServerError("this server is already a different replica")
        endpoints.activate_data(folder)
        result = services.ensure(copy.declared(), folder, client, env, folder, wait=write_gate.HOLD)
        if not result.answers:
            raise ServerError(result.said)


def switch_standby(folder: str, name: str) -> None:
    """Switch a server after its independently hosted instances acknowledge their routes."""
    if not moved_source(folder):
        _check(folder)
    with _switch_lock(folder):
        _switch_standby(folder, name)


def abort_switch(folder: str, name: str) -> None:
    """Release a pause left by an interrupted switch before write authority passed."""
    from lighthouse.core.db import write_gate

    _check(folder)
    with _switch_lock(folder):
        record = remote(folder, start=False).find(name)
        if not record.get("standby"):
            raise ServerError(f"{name} is not a server standby")
        if not ensure(folder):
            raise ServerError("the source data service could not start")
        with write_gate.connect(folder) as source:
            source.call("resume", {"move": str(record["copy"])})


def _switch_standby(folder: str, name: str) -> None:
    from lighthouse.core import services
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.machines import endpoints, machines_client, remote as remotes, service, store
    from lighthouse.utils import rpc

    operation = remote(folder, start=False)
    record = operation.find(name)
    if not record.get("standby") or record.get("scope") != "whole":
        raise ServerError(f"{name} is not a whole server standby")
    move = str(record["copy"])
    replacement_copy = f"former-{move}"
    if moved_source(folder):
        role = copy.role(folder)
        if write_gate.read_state(folder) != ("fenced", move) or not role or role["copy"] != replacement_copy:
            raise ServerError("this server already moved to a different standby")
        move_step("Reconnecting the former server")
        if not ensure_moved_source(folder):
            raise ServerError("the local replica could not restart")
        return
    _check(folder)

    unready = operation.unstaged_instances(record)
    if unready:
        raise ServerError("these instances have no staged route to the replacement: " + ", ".join(unready))
    if not ensure(folder):
        raise ServerError("the source data service could not start")

    move_step("Connecting to the standby")
    route = operation.standby_route(record)
    destination = route["folder"]
    link = f"move-{move[:12]}"
    with _data_supervisor(folder) as (client, env):
        previous = endpoints.data_route(folder)
        returned = local_return_plan(folder)
        if (previous and previous["machine"] != link and returned and returned.get("complete")
                and previous["machine"] == returned["link"]):
            running = next((p for p in client.list() if p["name"] == endpoints.DATA_JOB), None)
            if running is not None and running["state"] != "exited":
                client.stop(endpoints.DATA_JOB)
                if client.wait(endpoints.DATA_JOB, 20.0) is None:
                    raise ServerError("the previous server's outgoing endpoints did not stop")
            endpoints.clear_data_route(folder)
        endpoints.save_data_route(folder, link, route["sockets"])
        declared = service.server_declared()
        machine = services.ensure(declared, folder, client, env, folder)
        if not machine.answers:
            raise ServerError(machine.said)
        machines = machines_client.connect(machine.socket)
        with contextlib.closing(machines.rpc):
            entries = {entry["name"]: entry for entry in store.load(folder)}
            found = entries.get(link)
            if found is None:
                machines.add(link, record["reach"], destination)
            elif found["reach"] != record["reach"] or found["home"] != destination or store.instance(found):
                raise ServerError("the staged machine link points to a different server")
            _ensure_source_route(folder, client, env)
            deadline = time.monotonic() + write_gate.HOLD
            while True:
                state = machines.state(link)[0]
                if state["state"] == "reachable" and state.get("pid"):
                    break
                if time.monotonic() >= deadline:
                    raise ServerError("the outgoing machine link did not reach the standby")
                time.sleep(0.1)

    try:
        move_step("Pausing source writes and syncing the final changes")
        with write_gate.connect(folder) as source:
            positions = server_move.fence_source(source, move, os.path.realpath(folder), move,
                                                 lambda: operation.standby_positions(name))
        move_step("Starting the data server on the destination")
        operation.activate_standby(record, move, replacement_copy, folder)
        move_step("Reconnecting the former server")
        reconnect_source(folder, destination, replacement_copy, move, positions)
    except (OSError, ValueError, rpc.Error, remotes.RemoteError, ServerError) as exc:
        if write_gate.read_state(folder) == ("fenced", move):
            raise ServerError(f"{exc}. The source is fenced. Retry the switch to the same standby.") from None
        raise


def _remote(args: Any, home: str, folder: str) -> int:
    """`lighthouse server add --on | remove | update` (module doc)."""
    from lighthouse.core.machines import remote as remotes
    try:
        if args.what == "standby":
            if not args.path or not args.on or not args.whole or args.groups or args.port is not None or args.no_start:
                say("standby: give a new folder on --on <machine> and pass --whole to copy every group's data")
                return 2
            operation = remote(folder)
            got = operation.add(args.path, args.on, "whole", name=args.name, code=args.code, near=home, standby=True)
            say(f"standby {got['name']} on {got['machine']} is copying. "
                f"See its positions with lighthouse server standby-status {got['name']}.")
            operation.stage_replicas(str(got["name"]))
            return 0
        if args.what == "stage-replicas":
            if not args.path:
                say("stage-replicas: give the standby's name")
                return 2
            remote(folder, start=False).stage_replicas(args.path)
            say("replica routes staged")
            return 0
        if args.what == "standby-status":
            if not args.path:
                say("standby-status: give the standby's name")
                return 2
            import json
            print(json.dumps(remote(folder, start=False).standby_positions(args.path), indent=2))
            return 0
        if args.what == "add":
            scope = remotes.scope_of([g for g in (args.groups or "").split(",") if g.strip()], args.whole)
            say(f"making a Lighthouse instance of the server at {folder} on {args.on}, at {args.path} there")
            got = remote(folder, start=not args.no_start).add(
                args.path, args.on, scope, port=args.port, name=args.name, code=args.code, start=not args.no_start,
                near=home)
            say(f"the instance {got['name']} on {got['machine']}: "
                + (f"its platform answers at {got['address']} there" if got.get("address") else
                   f"made, not started (lighthouse server update {got['name']} starts it)"))
            return 0
        if not args.path:
            say(f"{args.what}: name the instance (lighthouse server status lists them)")
            return 2
        if args.what == "remove":
            got = remote(folder, start=False).remove(args.path, purge=args.purge, force=args.force)
            say(f"the instance {got['name']} on {got['machine']} is no longer the server's"
                + ("" if args.purge else f": its folders stay there ({got['home']}, {got['code']})"))
            return 0
        got = remote(folder).update(args.path, full=args.full)
        say(f"the instance {got['name']} on {got['machine']} runs this checkout's code"
            + (f" (at {str(got.get('commit'))[:8]})" if got.get("commit") else ""))
        return 0
    except remotes.RemoteError as exc:
        say(str(exc))
        return 1


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="lighthouse server", description="A split home's server: the folder holding the home's data, run by a "
        "supervisor of its own with the log service (and the database service in it) and db-watch alone (DESIGN.md, "
        "step 42). Its instance -- the home -- runs the rest: `lighthouse start` starts its server first.")
    ap.add_argument("what", choices=("start", "run", "stop", "status", "split", "join", "add", "remove",
                                    "update", "standby", "standby-status", "stage-replicas", "prepare-client",
                                    "switch", "abort-switch"),
                    help="start: its supervisor and services, each unless it runs; run: keep the data supervisor in the "
                         "foreground for a service manager; stop: them ended (the instance's "
                         "agents go on; refused while other instances use it, unless --force); status: what runs "
                         "there; split: a whole home's data moved to a server's folder beside it, the home its "
                         "instance; join: the data moved back, the home whole again; add: another instance of the "
                         "server, in a new folder (the path), started -- with --on, on another machine; remove, "
                         "update: an instance on another machine, by its name; standby: prepare a whole server "
                         "copy in a new folder on another machine; standby-status: show its applied positions; "
                         "prepare-client: run beside the current data server to validate a registered whole client "
                         "and acknowledge routes for its replicas; "
                         "switch: transfer this server to a prepared standby or client by name, or use this-client "
                         "from the original host to return over its configured link; "
                         "abort-switch: resume writes after an interrupted switch before the source is fenced")
    ap.add_argument("path", nargs="?", help="add: the new instance's folder (with --on: its home there); remove, "
                                            "update: the instance's name")
    ap.add_argument("--on", help="add: the machine the instance is made on (one `lighthouse machines list` lists)")
    ap.add_argument("--groups", help="add --on: the groups whose data the instance holds, separated by commas")
    ap.add_argument("--whole", action="store_true", help="add --on: every group's data copied to that machine (your "
                                                         "call: nothing is copied by default)")
    ap.add_argument("--name", help="add --on: the instance's name (default: its home's folder name)")
    ap.add_argument("--code", help="add --on: where Lighthouse's code goes there (default: <home there>-code)")
    ap.add_argument("--purge", action="store_true", help="remove: its home and code folder there removed too")
    ap.add_argument("--full", action="store_true", help="update: even where Lighthouse's supervisor changed -- every "
                                                        "agent of the instance ends")
    ap.add_argument("--port", type=int, help="add: where its platform listens (default: the first free from 4200)")
    ap.add_argument("--no-start", action="store_true", help="add: made, not started")
    ap.add_argument("--force", action="store_true", help="stop: even while other instances use the server; remove: "
                                                         "even where it can't be stopped there")
    ap.add_argument("--to", help="split: the server's folder (default: <home>-server; new or empty, on the home's disk)")
    ap.add_argument("--folder", help="the server's folder (default: the home's data folder, where the home is an "
                                     "instance)")
    ap.add_argument("--home", help="Lighthouse's home (default: LIGHTHOUSE_HOME, or ~/.lighthouse)")
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    home = os.path.abspath(os.path.expanduser(args.home)) if args.home else homes.lighthouse_home()
    if args.what in ("prepare-client", "switch", "abort-switch"):
        from . import server_clients
        from lighthouse.core.db import write_gate
        from lighthouse.core.clients import supervisor as sv
        from lighthouse.core.machines.remote import RemoteError
        from lighthouse.utils import rpc
        if not args.path:
            say(f"{args.what}: give the standby's name")
            return 2
        folder = os.path.realpath(os.path.expanduser(args.folder)) if args.folder else homes.data(home)
        try:
            plan = write_gate.client_plan(folder)
            if args.what == "prepare-client":
                server_clients.prepare(home, folder, args.path)
                say("the client's copy and replica routes are prepared")
                return 0
            if plan and plan.get("target") == args.path and write_gate.read_state(folder)[1] in (plan["prior"], plan["move"]):
                if args.what == "abort-switch":
                    resumed = server_clients.abort(folder, args.path)
                    say("writes resumed on the source server" if resumed else "the client move preparation was canceled")
                    return 0
                server_clients.switch(folder, args.path)
            elif args.path == RETURN_DESTINATION:
                if args.what == "abort-switch":
                    abort_local_switch(folder)
                else:
                    switch_to_local(folder)
            elif args.what == "abort-switch":
                abort_switch(folder, args.path)
            else:
                switch_standby(folder, args.path)
        except (ServerError, RemoteError, OSError, ValueError, rpc.Error, sv.Refused) as exc:
            say(str(exc))
            return 1
        if args.what == "abort-switch":
            say("writes resumed on the source server")
        else:
            say(f"the server moved to {args.path}; its local replica is ready")
        return 0
    if args.what in ("split", "join"):
        from . import split
        try:
            if args.what == "split":
                return split.split(home, args.to, Live(), say)
            return split.join(home, Live(), say)
        except (ServerError, RuntimeError) as exc:
            say(f"{exc} -- what was moved stays where it now is: `lighthouse server status` and `lighthouse status` say "
                f"what runs")
            return 1
    try:
        if args.what in ("start", "status"):
            folder = os.path.realpath(os.path.expanduser(args.folder)) if args.folder else homes.data(home)
            if moved_source(folder):
                if args.what == "start":
                    ready = ensure_moved_source(folder) if incoming_source(folder) else start_moved_server(folder)
                    return 0 if ready else 1
                if incoming_source(folder):
                    from lighthouse.core.db import client, copy
                    role = copy.role(folder)
                    assert role is not None
                    ready = client.ping(homes.db_socket(folder))
                    print(f"server:        {role['server']}\nlocal replica: {folder}"
                          + ("" if ready else "\n  the local replica does not answer"))
                    return 0 if ready else 1
                ready, status = moved_status(folder)
                print("\n".join(status))
                return 0 if ready else 1
        folder = folder_of(home, args.folder)
        if args.what == "standby-status":
            return _remote(args, home, folder)
        if args.what in ("remove", "update", "standby", "stage-replicas") or (args.what == "add" and args.on):
            from lighthouse.core.db import write_gate

            # Keep the registered destinations stable from the preflight
            # through the fence and activation.
            with _switch_lock(folder):
                _check(folder)
                if write_gate.read_state(folder)[0] != "open":
                    raise ServerError("the data server is held by a server move")
                return _remote(args, home, folder)
        if args.groups or args.whole or args.name or args.code:
            say("--groups, --whole, --name and --code go with --on: an instance on another machine")
            return 2
        if args.what == "add":
            if not args.path:
                say("add: give the new instance's folder (lighthouse server add <folder>)")
                return 2
            add(args.path, folder, args.port, start=not args.no_start)
            return 0
        if args.what == "status":
            print("\n".join(lines(folder)))
            return 0 if runs(folder) else 1
        if args.what == "run":
            return run_foreground(folder)
        if args.what == "start":
            from lighthouse.core.clients import supervisor as sv
            ran = runs(folder)
            if not ensure(folder):
                return 1
            if ran:
                say(f"the server runs at {folder} (its supervisor pid {sv.running(folder)})")
            return 0
        from lighthouse.core.clients import supervisor as sv
        pid = sv.running(folder)
        if pid is None:
            say(f"no server runs at {folder}")
            return 0
        own = homes.home_id(home) if homes.is_instance(home) else None
        others = serving(folder, own)
        if others and not args.force:              # (I6: their data and router would go from under them)
            say(f"not stopped: the server at {folder} serves other Lighthouse instances now -- "
                + ", ".join(f"{i['name']} (at {i['home']})" for i in others)
                + ". Stop them first (lighthouse --home <it> stop --all), or give --force")
            return 1
        if not stop(folder):
            say(f"the server's supervisor (pid {pid}) did not end in {STOP_WAIT:g} s")
            return 1
        mine = homes.is_instance(home) and os.path.realpath(homes.data(home)) == os.path.realpath(folder)
        say(f"stopped the server at {folder}: its log service and db-watch"
            + ("; the instance's agents go on running, what they write to the log tried again for a while, then "
               "refused, until it runs again (lighthouse server start)" if mine and sv.running(home) is not None else ""))
        return 0
    except (ServerError, RuntimeError) as exc:
        say(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
