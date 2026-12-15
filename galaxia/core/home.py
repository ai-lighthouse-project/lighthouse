"""The home's layout (DESIGN.md, "Steps 16-21", 3.8, as step 21's home move laid it out): what core keeps in a home's
run/ folder -- the supervisor's files, the services' sockets, what a running home has -- and where core's processes log;
and where the agent layer reads and keeps what it does in the home. Standard library only, and galaxia.utils.processes;
what the platform keeps in the home is its own (galaxia/platform/src/shared/home_folder.ts).

    <home>/
      config.toml           the settings (the agent layer's: galaxia/agents/settings/)
      machines.json         the machines other than this one, each reached by a link (0600: galaxia/core/machines)
      groups/<group>.toml   each group's settings
      plugins/              the user's own policies and harnesses, named in the settings by file
      log.db                the log: events, their types and properties, the withdrawn (core's log service writes it)
      agents/               the agent layer's own: agents.db, context.db (the context side's tables: the read log,
                            made items, preambles, the policy's own), coordinator.md, logs/, bin/galaxia
      run/                  what a running home has (0700): sockets, pid and lock files, tokens, records of what runs
      logs/                 core's processes' logs: the supervisor's, the services', the platform's
      data.json             (the split) an instance's only: {"folder": its server's folder}, where its data is

    A HOME SPLIT (DESIGN.md, step 42): a server's folder holds the data -- log.db, galaxia.db, agents/agents.db,
    agents/context.db, in the same places as a whole home's -- and runs only the log service (with the database
    service) and db-watch; it is marked by role.json ({"role": "server"}). The instance beside it is the home
    (settings, apps, the agents' terminals, every other service) with data.json naming that folder. A home with no
    data.json is whole: its data in itself, as before the split. Every path to a database, and the log and database
    services' sockets and lock, are found through `data(home)`.

    data(home)              the folder the home's data is in: data.json's folder, else the home itself;
                            DataUnreadable (its path and what is wrong) where data.json can't be read
    is_instance(home)       whether the home's data is in another folder (data.json)
    is_server(home)         whether the folder is a server's (role.json)
    point_data(home, folder), mark_server(folder)
                            data.json written in the home (None: removed, the home whole again); role.json written
    server_folder(home)     where `lighthouse server split` puts a home's data by default: <home>-server
    home_id(home)           (step 43) the home's id, its id.json's (made once): a Lighthouse instance is known by it, in
                            its server's agents.db (agents' instances.py) and where Galaxias are found (machines'
                            found.py)
    agents_db(home)         the agent layer's database, in the data folder: <data>/agents/agents.db

    run(home)               <home>/run, made 0700
    socket_path(home, name) a socket's path: run/<name>, or a file in the temporary folder where that is too long
    supervisor_socket(home) the supervisor's socket: run/supervisor.sock, or a temporary file where that is too long
    supervisor_token(home)  the owner's token, run/supervisor.token (the `galaxia` command's)
    supervisor_pid(home)    run/supervisor.pid
    context_socket(home)    the context service's socket: run/context.sock, or a temporary file where too long
    context_socket_named()  the context service's socket GALAXIA_CONTEXT_SOCKET names (CONTEXT_ENV), where it is the one
                            of GALAXIA_HOME's home
    log_socket(home)        the log service's socket: run/log.sock of the data folder, or a temporary file where too long
    db_socket(home)         (step 38) the database service's socket, served by the log service's process: run/db.sock
                            of the data folder, or a temporary file where too long
    log_lock(home)          the log service's lock: run/log.lock of the data folder
    router_socket(home)     (step 43) the server's router's socket: run/router.sock of the data folder
    upstream_db_socket(home), upstream_log_socket(home)
                            (step 45, R1) on an instance on another machine than its server's: the server's database
                            and log services, as its link's far end carries them there (galaxia/core/link/attach.py) --
                            run/upstream/db.sock and run/upstream/log.sock of the data folder, or temporary files where
                            too long; its router's is run/router.sock, router_socket's, as on the server's machine
    machines_file(home)     <home>/machines.json: the machines other than this one (galaxia/core/machines)
    machines_socket(home)   the machines service's socket: run/machines.sock, or a temporary file where too long
    machine_run(home, name) run/machines/<name>/ (0700): where another machine is reached from the home
    machine_socket(home, name)
                            another machine's supervisor as the home reaches it, through its link:
                            run/machines/<name>/supervisor.sock, or a temporary file where too long
    agents_socket(home)     AgentAPI's, the agent service's: run/galaxia.sock, or a temporary file where too long
    carried_socket(node, name), carried(node), agents_reached(home), launch_socket(node, name)
                            (32.2a, 32.3c2) a client's node folder: where its server's service `name` is carried
                            (run/server/<name>.sock, or a temporary folder's where too long), whether its endpoints
                            serve there, and the agent service an agent's own `galaxia actors` reaches from `home` --
                            the carried one on a client's node, else the home's own
    agents_lock(home), agents_pid(home)   run/agents.lock, run/agents.pid: the agent service's, one a home
    address_file(home)      run/address.json: where the platform serving the home listens ({url, pid, host, cwd})
    platform_running(home)  what that file says while the process it names runs; else None
    hook_records(home)      run/hook_servers/: a record of each hook server running ({pid, port, upstream})
    runs_dir(home, harness) run/runs/<harness>/: what a harness's runs keep while they run
    source_socket(home, n, machine=None), source_record(home, n, machine=None), source_records(home)
                            a context source's socket, and what its host says of it while it runs (step 20); with a
                            machine (32.3d2), its copy on that client: the splice to it, and its record
    log_db(home)            the log, <data>/log.db
    context_db(home)        the context side's database, <data>/agents/context.db
    is_copy(home)           whether the home is marked as a copy of another (COPY_MARK): no real harness starts there
    galaxia_home(env)       Lighthouse's home as a process's environment names it: GALAXIA_HOME, else ~/.galaxia
    logs(home)              <home>/logs: the supervisor's and its processes' logs

    UNDER TESTS (TESTING_ENV, GX_TESTING=1: set by the suite's guard, tests/_suite_home; the selection's runs,
    tests/selection; galaxia/testing's harness -- a name the tests' stripping of GALAXIA_* and AG_* leaves): a home
    that is one of the user's own Lighthouse folders -- ~/.galaxia, its server's folder, the clients' (OWN_FOLDERS, under
    $HOME or the account's own home), or a folder in one -- is refused, said with its path (UsersHome), wherever a
    command or a service picks its home: galaxia_home, point_at, the home kept to (galaxia(), the agent layer's
    folder), the context side's (paths.py), the CLI's, the clients' folder, a machine's home that defaults to it, the
    SDK's dial, the platform's (home_folder.ts) -- before anything there is opened or reached. A test that means it
    says so: DEFAULT_HOME_ENV=1. (What is read as the module is imported is never refused there: where it is used.)
    And (2026-12-10: a rehearsal's copy of ~/.galaxia, its data.json still naming ~/.galaxia-server, wrote the
    user's live agents.db) where a home's data is, and where its sockets are: a data.json naming one of the user's
    own folders (`data`), a socket of a home in one (`socket_path`: the supervisor's, the database service's, the
    log's, the router's), and a socket a variable names there (GALAXIA_DB_SOCKET, GALAXIA_LOG_SOCKET,
    GALAXIA_SUPERVISOR: `refused_socket`) -- refused the same way, said with the path and where it came from.

    users_own(folder)       whether `folder` is one of the user's own Lighthouse folders, or in one
    refused(home)           `home`, or UsersHome where it is the user's own under tests
    refused_socket(path, named)   `path`, or UsersHome where it is in one of the user's own under tests
"""

import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from galaxia.utils.processes import recorded, running

RUN = "run"
SUPERVISOR_SOCKET, SUPERVISOR_PID, SUPERVISOR_TOKEN = "supervisor.sock", "supervisor.pid", "supervisor.token"
CONTEXT_SOCKET = "context.sock"
LOG_SOCKET, LOG_LOCK = "log.sock", "log.lock"
DB_SOCKET = "db.sock"              # (step 38) the database service's, beside the log's: galaxia/core/db
ROUTER_SOCKET = "router.sock"      # (step 43) the server's router's: galaxia/core/router
#: (step 45, R1) the server's database and log services on an instance on another machine, as its link carries them
#: (galaxia/core/link/attach.py's SERVER_SOCKETS, the same names): in the data folder's run/upstream/
UPSTREAM_DB_SOCKET, UPSTREAM_LOG_SOCKET = "upstream/db.sock", "upstream/log.sock"
COPY_MARK = "copy.json"            # a home marked as a copy (DESIGN.md: the copied-home switch); the supervisor's too
SOCKET_MAX = 104                   # sun_path's size on macOS (Linux: 108), its NUL among them
DATA_FILE = "data.json"            # (the split) an instance's: {"folder": its server's folder}
ROLE_FILE = "role.json"            # (the split) a server folder's: {"role": "server"}
SERVER_ROLE = "server"
COPY_ROLE = "copy"                 # (step 45, R3) a copy's data folder's: {"role": "copy", "server", "copy"}
SERVER_SUFFIX = "-server"          # a home's server folder by default: <home>-server

_data_seen: Dict[str, Any] = {}    # home -> (data.json's mtime_ns and size, the folder it names): read again on change


class DataUnreadable(RuntimeError):
    """A home's data.json that can't be read, or names no folder: its path and what is wrong, in one line (the
    `galaxia` command says it as it is, before any command: cli/main.py)."""


def data(home: str) -> str:
    """The folder `home`'s data is in (module doc, A HOME SPLIT): the folder its data.json names -- absolute, or
    relative to the home -- else the home itself. A data.json that can't be read, or names no folder, is an error, said
    with its path: never taken for a whole home, which would open new, empty databases in the instance."""
    path = os.path.join(home, DATA_FILE)
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return home
    key = (st.st_mtime_ns, st.st_size)
    seen = _data_seen.get(home)
    if seen is not None and seen[0] == key:
        return _data_refused(home, seen[1])
    try:
        with open(path, encoding="utf-8") as f:
            folder = json.load(f).get("folder")
    except (OSError, ValueError, AttributeError) as e:
        raise DataUnreadable(f"{path} can't be read ({e}): it should say where this home's data is") from None
    if not isinstance(folder, str) or not folder.strip():
        raise DataUnreadable(f"{path} names no folder: it should say where this home's data is")
    folder = os.path.abspath(os.path.join(home, os.path.expanduser(folder.strip())))
    _data_seen[home] = (key, folder)
    return _data_refused(home, folder)


def _data_refused(home: str, folder: str) -> str:
    """`folder`, where `home`'s data.json names it -- or, under tests, UsersHome where it is one of the user's own
    (module doc, UNDER TESTS): a test's copy of the user's home never reaches the user's server."""
    if _under_tests() and users_own(folder) and not users_own(home):
        raise UsersHome(f"{os.path.join(home, DATA_FILE)} names {folder}, the user's own Lighthouse folder, and this runs "
                        f"under tests ({TESTING_ENV}=1): refused -- a copy of the user's home is given a server of the "
                        f"test's own (its data.json rewritten), or {DEFAULT_HOME_ENV}=1 where a test means the user's own")
    return folder


def is_instance(home: str) -> bool:
    return os.path.exists(os.path.join(home, DATA_FILE))


def copied(home: str) -> bool:
    """(step 45, R3) Whether `home` is an instance on another machine than its server's: its data folder a copy's (its
    role.json says "copy": galaxia/core/db/copy.py) -- its log and database sockets the copy service's, here."""
    if not is_instance(home):
        return False
    try:
        with open(os.path.join(data(home), ROLE_FILE), encoding="utf-8") as f:
            return json.load(f).get("role") == COPY_ROLE
    except (OSError, ValueError, AttributeError):
        return False


def split_here(home: str) -> bool:
    """(step 45) Whether `home` is an instance whose server is on this machine: its log service and db-watch its
    server's supervisor's (A HOME SPLIT) -- not a whole home, nor one whose data is a copy (`copied`)."""
    return is_instance(home) and not copied(home)


def is_server(home: str) -> bool:
    try:
        with open(os.path.join(home, ROLE_FILE), encoding="utf-8") as f:
            return json.load(f).get("role") == SERVER_ROLE
    except (OSError, ValueError, AttributeError):
        return False


def _write_json(path: str, value: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def point_data(home: str, folder: Optional[str]) -> None:
    """`home`'s data.json naming `folder` (absolute); None: removed, the home whole again."""
    path = os.path.join(home, DATA_FILE)
    _data_seen.pop(home, None)
    if folder is None:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return
    _write_json(path, {"folder": os.path.abspath(os.path.expanduser(folder))})


def mark_server(folder: str, *, initial_instance: Optional[str] = None) -> None:
    role = {"role": SERVER_ROLE}
    if initial_instance is not None:
        role["initial_instance"] = initial_instance
    _write_json(os.path.join(folder, ROLE_FILE), role)


def server_folder(home: str) -> str:
    return os.path.abspath(home).rstrip(os.sep) + SERVER_SUFFIX


ID_FILE = "id.json"


def home_id(home: str) -> str:
    """(module doc) The home's id: its id.json's, made once -- where two processes make one at once, the first's kept."""
    path = os.path.join(home, ID_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh).get("id")
        if isinstance(got, str) and got:
            return got
    except (OSError, ValueError, AttributeError):
        pass
    made = uuid.uuid4().hex
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"id": made, "made": time.time()}, fh)
    try:
        os.link(tmp, path)                          # (made once: another made first, its kept)
    except FileExistsError:
        pass
    finally:
        os.unlink(tmp)
    return home_id(home)


def run(home: str, make: bool = False) -> str:
    path = os.path.join(home, RUN)
    if make:
        os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def socket_path(home: str, name: str) -> str:
    """`name` (a socket's file name, e.g. "log.sock") in the home's run/, or -- where that path is too long for a
    socket -- a file in the temporary folder named by a hash of the home's real path, galaxia-<hash>-<name less
    .sock>.sock, so that every process of the home finds the same one however it spells the home's path (the
    supervisor's own `socket_path` computes the same for its socket). Every socket of a home is placed by it: the
    supervisor's clients', each declared service's (galaxia/core/services), a context source's. A name in a folder of
    run/ ("upstream/db.sock") is one file there: its "/" a "-" (galaxia-<hash>-upstream-db.sock); galaxia/core/link/
    attach.py places the far end's sockets by the same rule, its own copy of it. Under tests, a home that is one of the
    user's own, or in one, refused (UsersHome: module doc, UNDER TESTS)."""
    refused_socket(os.path.join(home, RUN, name), f"{home}'s")
    sock, real = os.path.join(home, RUN, name), os.path.realpath(home)
    if len(os.fsencode(os.path.join(real, RUN, name))) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(real)).hexdigest()[:16]
        stem = (name[:-5] if name.endswith(".sock") else name).replace("/", "-")
        return os.path.join(tempfile.gettempdir(), f"galaxia-{key}-{stem}.sock")
    if len(os.fsencode(sock)) >= SOCKET_MAX:
        return os.path.join(real, RUN, name)
    return sock


def supervisor_socket(home: str) -> str:
    return socket_path(home, SUPERVISOR_SOCKET)


def supervisor_token(home: str) -> str:
    return os.path.join(home, RUN, SUPERVISOR_TOKEN)


def supervisor_pid(home: str) -> str:
    return os.path.join(home, RUN, SUPERVISOR_PID)


def context_socket(home: str) -> str:
    return socket_path(home, CONTEXT_SOCKET)


#: Where a process finds the home's context service (galaxia/agents/context/service.py): what the agent service sets,
#: and what the processes it starts -- the hook relays, the harnesses and their plugins -- inherit.
CONTEXT_ENV = "GALAXIA_CONTEXT_SOCKET"


def context_socket_named(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The context service's socket, where CONTEXT_ENV names it and it is the one of the home GALAXIA_HOME is in -- never
    another's: a test run in an agent's shell, on a home of its own, never reaches the agent's; else None."""
    env = os.environ if env is None else env
    given, named = env.get(CONTEXT_ENV), env.get("GALAXIA_HOME")
    if not given or not named:
        return None
    home = os.path.abspath(os.path.expanduser(named))
    # (32.3c2) a client's node folder's carried endpoint is its server's context service, reached over the link
    return given if given in (context_socket(home), carried_socket(home, "context")) else None


#: a client's node: run/server/, where its server's services are carried, and what its endpoints say of them
SERVER_RUN, ENDPOINTS_SAID = "server", "endpoints.json"


def carried_socket(node: str, name: str) -> str:
    """(32.2a) A client's node folder `node`: its server's service `name` carried there (galaxia/core/machines/
    endpoints.py serves it) -- run/server/<name>.sock, 0600 in a 0700 folder; where that path is too long for a socket,
    in a 0700 folder of its own in the temporary folder, named by a hash of the node's real path."""
    sock = os.path.join(node, RUN, SERVER_RUN, f"{name}.sock")
    if len(os.fsencode(os.path.realpath(sock))) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(os.path.realpath(node))).hexdigest()[:16]
        return os.path.join(tempfile.gettempdir(), f"galaxia-{key}-server", f"{name}.sock")
    return sock


def launch_socket(node: str, name: str) -> str:
    """(32.3c2) Where a run's drivers/later.py waits for its launch on a client: <node>/run/launch/<name>.sock, or --
    where that path is too long for a socket -- in a 0700 folder of its own in the temporary folder, named by a hash of
    the node's real path. Worked out on the client (its own temporary folder), by later.py and its launch helper both."""
    sock = os.path.join(node, RUN, "launch", f"{name}.sock")
    if len(os.fsencode(os.path.realpath(os.path.dirname(sock)))) + len(os.fsencode(name)) + 7 >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(os.path.realpath(node))).hexdigest()[:16]
        return os.path.join(tempfile.gettempdir(), f"galaxia-{key}-launch", f"{name}.sock")
    return sock


def carried(node: str) -> bool:
    """(32.3c2) Whether `node` is a client's node folder whose endpoints serve its server's services there."""
    return os.path.isfile(os.path.join(node, RUN, SERVER_RUN, ENDPOINTS_SAID))


def agents_reached(home: str) -> str:
    """(32.3c2) The agent service an agent's own `galaxia actors` reaches from `home` (its GALAXIA_HOME): on a client's
    node, its server's, carried over the link; else the home's own."""
    return carried_socket(home, "agents") if carried(home) else agents_socket(home)


def log_socket(home: str) -> str:
    return socket_path(data(home), LOG_SOCKET)


def db_socket(home: str) -> str:
    return socket_path(data(home), DB_SOCKET)


def router_socket(home: str) -> str:
    """(step 43) The server's router's socket: run/router.sock of the data folder, or a temporary file where too long."""
    return socket_path(data(home), ROUTER_SOCKET)


def upstream_db_socket(home: str) -> str:
    """(step 45, R1) The server's database service as an instance on another machine reaches it: its link's far end
    listens there (galaxia/core/link/attach.py) -- run/upstream/db.sock of the data folder, or a temporary file."""
    return socket_path(data(home), UPSTREAM_DB_SOCKET)


def upstream_log_socket(home: str) -> str:
    """(step 45, R1) The server's log service, the same way: run/upstream/log.sock of the data folder."""
    return socket_path(data(home), UPSTREAM_LOG_SOCKET)


def log_lock(home: str) -> str:
    return os.path.join(data(home), RUN, LOG_LOCK)


MACHINES_FILE, MACHINES_SOCKET, MACHINES_RUN = "machines.json", "machines.sock", "machines"


def machines_file(home: str) -> str:
    return os.path.join(home, MACHINES_FILE)


def machines_socket(home: str) -> str:
    return socket_path(home, MACHINES_SOCKET)


def machine_run(home: str, name: str) -> str:
    return os.path.join(home, RUN, MACHINES_RUN, name)


def machine_socket(home: str, name: str) -> str:
    """Machine `name`'s supervisor, as the home reaches it through its link (step 23): run/machines/<name>/
    supervisor.sock, or -- where that path is too long for a socket -- a file in the temporary folder named by a hash
    of the home's real path and the machine's name, galaxia-<hash>-machine.sock (`socket_path`'s rule, a machine's)."""
    sock = os.path.join(machine_run(home, name), SUPERVISOR_SOCKET)
    real = os.path.join(os.path.realpath(home), RUN, MACHINES_RUN, name, SUPERVISOR_SOCKET)
    if len(os.fsencode(real)) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(os.path.realpath(home)) + b"\0" + os.fsencode(name)).hexdigest()[:16]
        return os.path.join(tempfile.gettempdir(), f"galaxia-{key}-machine.sock")
    if len(os.fsencode(sock)) >= SOCKET_MAX:
        return real
    return sock


AGENTS_SOCKET, AGENTS_LOCK, AGENTS_PID = "galaxia.sock", "agents.lock", "agents.pid"
ADDRESS = "address.json"
HOOK_RECORDS, RUNS = "hook_servers", "runs"


def agents_socket(home: str) -> str:
    return socket_path(home, AGENTS_SOCKET)


def agents_lock(home: str) -> str:
    return os.path.join(home, RUN, AGENTS_LOCK)


def agents_pid(home: str) -> str:
    return os.path.join(home, RUN, AGENTS_PID)


def address_file(home: str) -> str:
    return os.path.join(home, RUN, ADDRESS)


SAME_START = 2.0                # seconds two readings of a process's start may differ by (ps gives whole seconds)


def platform_named(home: str) -> Optional[dict]:
    """What the home's address file says, {url, pid, ...}; None for none, or one that can't be read."""
    try:
        with open(address_file(home), encoding="utf-8") as fh:
            said = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(said, dict) or not isinstance(said.get("url"), str):
        return None
    return said


def platform_running(home: str) -> Optional[dict]:
    """What the home's address file says while the process it names runs; else None (the file a platform left as it
    ended, or one whose pid another process has since)."""
    said = platform_named(home)
    if said is None:
        return None
    pid = said.get("pid")
    if not isinstance(pid, int) or pid <= 0 or not running(pid):
        return None
    return said


def hook_records(home: str) -> str:
    return os.path.join(home, RUN, HOOK_RECORDS)


def runs_dir(home: str, harness: str) -> str:
    return os.path.join(home, RUN, RUNS, harness)


SOURCES_RUN = "sources"            # (32.3d2) run/sources/: the splices to the copies of the context sources on clients


def source_socket(home: str, name: str, machine: Optional[str] = None) -> str:
    """Context source `name`'s socket (step 20): run/source-<name>.sock, or a temporary file where too long. (32.3d2)
    With `machine`, a client of the home: the splice to its copy there (the agent service serves it, the context
    workers ask through it) -- run/sources/<name>@<machine>.sock, 0600 in a 0700 folder; where that path is too long
    for a socket, in a 0700 folder of its own in the temporary folder, named by a hash of the home's real path."""
    if not machine:
        return socket_path(home, f"source-{name}.sock")
    sock = os.path.join(home, RUN, SOURCES_RUN, f"{name}@{machine}.sock")
    real = os.path.join(os.path.realpath(home), RUN, SOURCES_RUN, f"{name}@{machine}.sock")
    if len(os.fsencode(real)) >= SOCKET_MAX or len(os.fsencode(sock)) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(os.path.realpath(home))).hexdigest()[:16]
        return os.path.join(tempfile.gettempdir(), f"galaxia-{key}-sources", f"{name}@{machine}.sock")
    return sock


def source_record(home: str, name: str, machine: Optional[str] = None) -> str:
    """What its host says of context source `name` while it runs (run/source-<name>.json, 0600): its socket, its
    token, whether it is off. (32.3d2) With `machine`: its copy on that client's, run/source-<name>@<machine>.json --
    its socket the splice, the agents it serves there."""
    return os.path.join(home, RUN, f"source-{name}@{machine}.json" if machine else f"source-{name}.json")


def source_records(home: str) -> List[str]:
    """Every context source's record in run/ (their paths)."""
    folder = os.path.join(home, RUN)
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return sorted(os.path.join(folder, n) for n in names if n.startswith("source-") and n.endswith(".json"))


_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


LOG_DB = "log.db"
CONTEXT_DB = "context.db"               # in the agent layer's folder


def log_db(home: str, group: Optional[str] = None) -> str:
    """The log, every group's events: <data>/log.db (`group`: any; one file since step 21's home move)."""
    return os.path.join(data(home), LOG_DB)


def context_db(home: str) -> str:
    """The context side's database: <data>/agents/context.db."""
    return os.path.join(data(home), AGENT_FOLDER, CONTEXT_DB)


def agents_db(home: str) -> str:
    """The agent layer's database: <data>/agents/agents.db."""
    return os.path.join(data(home), AGENT_FOLDER, AGENT_DATABASE)


def is_copy(home: Optional[str]) -> bool:
    return bool(home) and os.path.exists(os.path.join(home, COPY_MARK))


#: The user's own Lighthouse folders in their home, by their names before the rename to Lighthouse -> their names now
#: (RENAME.md, stage C1; `own_folder`)
RENAMED = {".galaxia": ".lighthouse", ".galaxia-server": ".lighthouse-server",
           ".galaxia-clients": ".lighthouse-clients"}


def own_folder(before: str, user: Optional[str] = None) -> str:
    """The user's own Lighthouse folder by its name before the rename (".galaxia", its server's, its clients': RENAMED),
    as Lighthouse takes it where no setting names one: by that name where a folder of it is there, a folder of its
    own -- the user's from before the rename, kept where it is until they move it, which leaves a link at the old
    name -- else by its name now. A folder of the new name beside a real old one changes nothing: the old one is still
    it. `user`: the folder the user's home is (~)."""
    top = os.path.expanduser("~") if user is None else user
    old = os.path.join(top, before)
    if os.path.isdir(old) and not os.path.islink(old):
        return old
    return os.path.join(top, RENAMED.get(before, before))


def galaxia_home(env: Optional[Mapping[str, str]] = None) -> str:
    env = os.environ if env is None else env
    if env.get("GALAXIA_HOME"):
        return refused(os.path.abspath(os.path.expanduser(env["GALAXIA_HOME"])))
    return refused(own_folder(".galaxia"))


TESTING_ENV = "GX_TESTING"                      # "1": under tests (module doc, UNDER TESTS)
DEFAULT_HOME_ENV = "GX_TESTING_DEFAULT_HOME"    # "1": a test that means the user's own home (the default's own test)
# the user's own Lighthouse folders, in their home, by their names before the rename and now (RENAMED)
OWN_FOLDERS = (*RENAMED, *RENAMED.values())
_own_seen: Dict[Tuple[str, str], bool] = {}     # (a folder, $HOME) -> whether it is the user's own


class UsersHome(RuntimeError):
    """A home refused under tests: one of the user's own Lighthouse folders (module doc, UNDER TESTS)."""


def _own_folders() -> Set[str]:
    tops = {os.path.expanduser("~")}
    try:
        import pwd
        tops.add(pwd.getpwuid(os.getuid()).pw_dir)          # (the account's own, whatever $HOME says)
    except (ImportError, KeyError, AttributeError):
        pass
    return {os.path.realpath(os.path.join(top, name)) for top in tops for name in OWN_FOLDERS}


def users_own(folder: str) -> bool:
    key = (folder, os.environ.get("HOME", ""))
    got = _own_seen.get(key)
    if got is None:
        real = os.path.realpath(os.path.expanduser(folder))
        got = _own_seen[key] = any(real == own or real.startswith(own + os.sep) for own in _own_folders())
    return got


def _under_tests() -> bool:
    return os.environ.get(TESTING_ENV) == "1" and os.environ.get(DEFAULT_HOME_ENV) != "1"


def refused_socket(path: str, named: str = "") -> str:
    """`path`, a socket -- or, under tests, UsersHome where it is in one of the user's own Lighthouse folders (module doc,
    UNDER TESTS), said with its path and `named`: where it came from (a variable, a home's)."""
    if not path or not _under_tests() or not users_own(os.path.dirname(path)):
        return path
    raise UsersHome(f"{path}{f' ({named})' if named else ''} is a socket in the user's own Lighthouse folder, and this runs "
                    f"under tests ({TESTING_ENV}=1): refused -- give the test a home of its own, or set "
                    f"{DEFAULT_HOME_ENV}=1 where a test means the user's own")


def refused(home: str) -> str:
    """`home` -- or, under tests (TESTING_ENV), UsersHome where it is one of the user's own Lighthouse folders, or in one,
    unless the test means it (DEFAULT_HOME_ENV): said with its path, before anything there is opened or reached."""
    if os.environ.get(TESTING_ENV) != "1" or os.environ.get(DEFAULT_HOME_ENV) == "1" or not users_own(home):
        return home
    raise UsersHome(f"{home} is the user's own Lighthouse folder, and this runs under tests ({TESTING_ENV}=1): refused -- "
                    f"give it a home of the test's own (GALAXIA_HOME, --home), or set {DEFAULT_HOME_ENV}=1 where a "
                    f"test means the user's own")


def logs(home: str) -> str:
    return os.path.join(home, "logs")


# ---------------------------------------------------------------- the agent layer's, in the home
#
# Where the agent layer reads from and keeps what it does: Lighthouse's own home (GALAXIA: GALAXIA_HOME, else ~/.galaxia,
# or the one `point_at` was given) -- its settings (config.toml, groups/<group>.toml, plugins/), the log (log.db), its
# own folder (agents/). HOME is the same folder: the context side's home, which was ag's (<home>/ag) until step 21.
# GALAXIA and HOME are module attributes, so a test (or `--home`) can point them elsewhere: `point_at`.
#
# Of each read, the harness's process that made the call (`_reads.pid`, `pid_started`: when it started -- on Linux the
# boot's id and its start in clock ticks, as /proc gives them; on macOS its start to the microsecond, as the kernel gives
# it), which galaxia/utils/processes/recorded.py's `alive` tells still runs or not.

ENV = "GALAXIA_HOME"                    # Lighthouse's home, when it is not the default
DEFAULT = own_folder(".galaxia")        # ~/.galaxia where that is the user's folder from before, else ~/.lighthouse
GROUPS = "groups"
GALAXIA = os.path.abspath(os.path.expanduser(os.environ.get(ENV) or DEFAULT))
HOME = GALAXIA


def point_at(galaxia: str) -> str:
    """Lighthouse's home `galaxia` kept to from now on in this process -> the Lighthouse home before. (Under tests, the
    user's own refused: UsersHome, the home kept to left as it was.)"""
    global GALAXIA, HOME
    before = GALAXIA
    GALAXIA = HOME = refused(os.path.abspath(os.path.expanduser(galaxia)))
    return before


def galaxia() -> str:
    """Lighthouse's home, as HOME names it (a test may point HOME alone elsewhere); under tests, the user's own refused
    (the default read as this module was imported, GALAXIA_HOME not set)."""
    return refused(HOME)


def groups_dir() -> str:
    return os.path.join(galaxia(), GROUPS)


def group_key(group: str) -> str:
    """A group's name as its file is named: unsafe characters `_`, none "unknown"."""
    key = _UNSAFE.sub("_", (group or "").strip())
    return "unknown" if key in ("", ".", "..") else key


def group_dir(group: str) -> str:
    """The group's settings file without its `.toml`: groups/<key> (the settings package adds it)."""
    return os.path.join(groups_dir(), group_key(group))


def group_file(group: str) -> str:
    return group_dir(group) + ".toml"


def home_db() -> str:
    """The log: every group's events (log_db)."""
    return log_db(HOME)


def merged() -> bool:
    """Whether every group's events are in the home's one database: always, since step 21's home move."""
    return True


def db_path(group: str) -> str:
    """The database a group's events are in: the log."""
    return home_db()


def llm_log_dir() -> str:
    return os.path.join(agent_folder(HOME), AGENT_LOGS, "llm")


def _darwin_parent(pid: int) -> Optional[int]:
    """macOS: process `pid`'s parent (galaxia/utils/processes/darwin.py's `parent`); None: no such process, or the
    kernel could not be asked."""
    from galaxia.utils.processes import darwin
    try:
        return darwin.parent(pid)
    except OSError:
        return None


def runs_under(pid: Any, root: Any) -> bool:
    """Whether process `pid` is `root` or runs under it, its parents walked up -- Linux's /proc, macOS's kernel
    (recorded.py's `SYSTEM`; since 2026-12-09): a harness whose command is a wrapper -- codex's `codex` starts the
    real codex as its child -- makes its calls from below the process the platform started. False when either is not
    known, or it cannot be told: a process on the way that can't be read (ended meanwhile) is not under it."""
    if not isinstance(pid, int) or not isinstance(root, int):
        return False
    for _ in range(16):
        if pid == root:
            return True
        if recorded.SYSTEM == "darwin":
            up = _darwin_parent(pid)
            if up is None:
                return False
            pid = up
        else:
            try:
                with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as fh:
                    pid = int(fh.read().rsplit(")", 1)[1].split()[1])     # its parent
            except (OSError, ValueError, IndexError):
                return False
        if pid <= 1:
            return False
    return False


def hook_servers() -> List[Dict[str, Any]]:
    """The hook servers that are still running: {port, pid, upstream}. Their records
    are only read: a dead one's is left for ag to remove."""
    d = hook_records(HOME)
    found = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, name), encoding="utf-8") as fh:
                s = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(s, dict) and running(s.get("pid")):
            found.append({"port": s.get("port"), "pid": s.get("pid"), "upstream": s.get("upstream")})
    return found


# ---- the agent layer's own folder
#
# The agent layer's own folder of Lighthouse's home, <lighthouse home>/agents/:
#
#     agents.db            its database (the store's db.py): the agents it started, watches, the state follower's
#                          snapshot, ... -- each table declared by the module that keeps it
#     context.db           the context side's database: the read log, made items, preambles, the policy's own tables
#                          (the context server writes it, with log.db attached: galaxia/agents/context/store/)
#     coordinator.md       the home's own instructions for a coordinator agent, where the reader wrote some
#                          (galaxia/agents/organization/scopes.py's `instructions`)
#     logs/                what each agent's process printed (<agent>.log), and the context side's logs: each group's
#                          worker (groups/<group>/), the hook servers', the context model's calls (llm/)
#     bin/galaxia          the `galaxia` command as the agent layer runs it, first on each agent's PATH
#                          (galaxia/agents/execution/runtime/launch.py)
#
# The rest of Lighthouse's home is the application's (its server's galaxia_home.py), which never opens this folder: it
# reaches the agent layer through AgentAPI alone (tests/test_layers.py).

AGENT_FOLDER = "agents"                 # the agent layer's own folder of Lighthouse's home
AGENT_DATABASE = "agents.db"
COORDINATOR_INSTRUCTIONS = "coordinator.md"
AGENT_LOGS = "logs"
AGENT_BIN = "bin"


def agent_folder(root: Optional[str] = None) -> str:
    """The agent layer's own folder of Lighthouse's home `root` (None: the one it keeps to: GALAXIA)."""
    return os.path.join(root or refused(GALAXIA), AGENT_FOLDER)


def agent_database() -> str:
    return agents_db(refused(GALAXIA))


def coordinator_instructions_file() -> str:
    return os.path.join(agent_folder(), COORDINATOR_INSTRUCTIONS)


def agent_logs() -> str:
    """The agent layer's logs: <home>/agents/logs."""
    return os.path.join(agent_folder(), AGENT_LOGS)


def agent_log_file(session_id: str) -> str:
    return os.path.join(agent_folder(), AGENT_LOGS, f"{session_id}.log")


def agent_bin_folder() -> str:
    return os.path.join(agent_folder(), AGENT_BIN)
