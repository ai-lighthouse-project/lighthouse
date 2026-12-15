"""Codex's machine part (DESIGN.md, "Step 23": agents' tools run by apps; its plugin's `machine`): its own machine side
run by an executor app, through its exec-server protocol.

**Launched** for an agent whose machine tools go to an executor (`Run.machine`): CODEX_EXEC_SERVER_URL at the relay's
ws://.../x/<agent>/exec. Codex keeps its own tools and the model sees no change; every command it runs, every file
`apply_patch` reads and writes, its look for and read of AGENTS.md, `.git` and skills, and its environment's MCP
configuration go through that protocol (23.0) -- `codex exec`, its interactive terminal (which runs embedded with it:
`--no-daemon` or not) and `codex app-server` all take it from the variable. Where the agent reaches its machine through
galaxia_exec alone (the machine's `own_tools` false, `[agents] machine_tools`: DESIGN.md, "Step 33", 33.5), its
commands and file writes are refused here, in words that send its model to galaxia_exec (TURNED_OFF): no option of
Codex's leaves exec_command and apply_patch out of its tools.

**ExecServer** speaks the protocol (codex-rs/exec-server, CHECKED_WITH: JSON-RPC over a WebSocket, one message a frame,
no "jsonrpc" member) and makes each call the executor's:

    initialize, environment/info   {sessionId, environmentInfo: {shell (bash: the executor runs `bash -lc`),
                                   executorVersion (its Codex's), cwd (the executor's folder)}}; `initialized` taken
    process/start                  `run` in the background ({processId, sandboxType: "none"}): its argv a command line
                                   (`bash -lc X` -> X), `cwd`, `env` (and an `envPolicy`'s `set`) over the executor's,
                                   its input kept open where it is a terminal or `pipeStdin`, `followed` (Codex reads
                                   it to its end: the agent is told nothing of its end); then its output pumped
                                   (`output`, waiting) into `process/output` notifications (stream "pty" for a terminal,
                                   else "stdout": the executor keeps one stream), then `process/exited` and
                                   `process/closed`, each with the next seq
    process/read                   the chunks after `afterSeq` (waiting up to `waitMs` for one), {chunks, nextSeq,
                                   exited, exitCode, closed, failure}
    process/write                  `input` ({status: "accepted"}, "unknownProcess")
    process/terminate, process/signal   `stop` (its process group; an interrupt is a stop)
    fs/readFile, fs/writeFile      `read` / `write` (base64 both ways)
    fs/getMetadata                 `stat` ({isDirectory, isFile, isSymlink, size, createdAtMs, modifiedAtMs}: created as
                                   modified, the executor knows no other) -- of the same name in each folder above too,
                                   in one call, and answered from that for a moment (Known)
    fs/createDirectory, fs/readDirectory, fs/remove   `mkdir`, `list`, `remove` (`force`: nothing there is no error)
    fs/copy                        `read` + `write` for a file, `run` of cp -R for a folder
    fs/canonicalize                `run` of realpath
    fs/open, fs/readBlock, fs/close   a read handle, its blocks `read` slices (no writing handle: the capability is not
                                   offered)
    environmentConfig/read         no layers: the executor's machine adds no configuration (its MCP servers) of its own

A call cut off with the executor's machine's link -- a command's start (given a call of its own, so the executor answers
the command it started) or a read of its output -- is asked again once the machine is back (executor.py's `again`):
the command ran on there meanwhile.

A path Codex gives in its own folder (where it was started, on the home) is the same path in the executor's folder,
as the executor says it (executor.py's Where): not the same folder where the executor is another machine's. Its task
sent to another machine or folder since, the executor serving it is another: a path in the folder learned refused as
outside it says so; the folder is learned again and the request answered there (executor.py's Moved) -- a path in the
former executor's folder, which Codex was told as its environment's, the same path in the new one's.

Codex looks up the tree, folder by folder to /, for `.git` (and for `.agents/skills`, AGENTS.md) around each command
it runs: some 20-40 fs/getMetadata a time, each an app call through the platform, and each recorded. So a metadata
request asks the executor of the same name in every folder above at once (`stat`'s `paths`), and the rest of that walk
is answered from what it said (Known): for BURST seconds, and until this connection writes, removes, copies or starts a
command, or another executor serves it. An executor of before `paths` answers one path, as asked.

An error is the protocol's: -32004 for nothing there -- the executor's "no such file", or a path outside its folders,
which Codex's look up the tree for `.git` and AGENTS.md meets -- -32600 for another refusal, -32601 for a method not
served (fs/walk, fs/watchMissing, capability discovery, http/request). Codex's sandbox (`sandbox` of a command or a
write) is not applied: the executor's folders are the bound. A connection's commands are stopped when it closes, as
Codex's own server does.
"""

import asyncio
import base64
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, unquote, urlsplit

from galaxia.agents.model import message_types
from galaxia.agents.model.settings import MACHINE_HARNESS, MACHINE_MCP

from ..base import MachineBase
from ..executor import ExecutorError, Machine, Moved, Where, again, route

#: A run's token in its environment, and where its exec-server url carries it (galaxia/utils/run_token.py's VAR and
#: QUERY: the harness kit imports none of Lighthouse's own)
RUN_TOKEN, RUN_TOKEN_QUERY = "GALAXIA_RUN_TOKEN", "run_token"
#: The Codex versions whose exec-server protocol this was checked against (its version is told the executor's).
CHECKED_WITH = ("0.169.1", "0.174.0")
#: How long a pump's `output` waits for more (s), and the most bytes one `process/read` gives.
PUMP_WAIT, READ_MOST = 20.0, 1 << 20
NOT_FOUND, INVALID, INTERNAL, NO_METHOD, BAD_PARAMS = -32004, -32600, -32603, -32601, -32602
#: What is refused where the agent reaches its machine through galaxia_exec alone (the machine's `own_tools` false:
#: DESIGN.md, "Step 33", 33.5) -- each method's refusal, which Codex hands its model, `{exec}` the name its
#: model calls galaxia_exec by (the machine's `exec_name`: a model without the told line -- an agent with instructions
#: of its own, a coordinator -- went looking for it otherwise): a command it starts (exec_command), a file it writes,
#: makes, removes or copies (apply_patch); its own reads (AGENTS.md, .git, skills, its environment) are served as before.
TURNED_OFF = {
    "process/start": "exec_command is turned off here: run the command in a Python program with {exec} instead "
                     "-- {exec}({{code: \"print({obj}.machine.run('<command>')['output'])\"}}). Do not call "
                     "exec_command again.",
    **dict.fromkeys(("fs/writeFile", "fs/createDirectory", "fs/remove", "fs/copy"),
                    "apply_patch and file writes are turned off here: edit files in a Python program with {exec} "
                    "instead -- {obj}.machine.replace(path, old, new) or .write(path, content) in its code. Do not "
                    "call apply_patch again."),
}
#: The executor's word for a directory, its `stat`'s and `list`'s type (apps/executor/executor/files.py): no folder of
#: the list's.
DIRECTORY = "folder"
SHELLS = ("bash", "sh")


class CodexMachine(MachineBase):
    """Codex's machine part (its harness class's members of it)."""

    machine_route = "exec"
    direct_app_tool_modes = (MACHINE_HARNESS, MACHINE_MCP)
    machine_mcp_instructions = (
        "Use the executor tools on the ag-apps MCP server to run commands and work with files. "
        "Use the executor's run, read, edit and write tools. Codex's exec_command and apply_patch "
        "are disabled for this session."
    )

    def machine_launch(self, run, relay: str) -> Tuple[List[str], Dict[str, str], List[str]]:
        """CODEX_EXEC_SERVER_URL at the relay's route for its agent -- with its run's token in its query, where it has
        one (step 32.3b1: Codex's exec-server client sends no header of the launch's; the relay keeps no token, and
        passes on the one each connection carries; the url said here with the token hidden); its version kept for the
        route to say (`executorVersion`)."""
        url = route(relay, run.machine.agent if run.machine is not None else "", self.machine_route or "exec")
        token = (run.env or {}).get(RUN_TOKEN)
        said = f"{url}?{RUN_TOKEN_QUERY}=<run token>" if token else url
        url = f"{url}?{RUN_TOKEN_QUERY}={quote(token, safe='')}" if token else url
        version = codex_version(list(run.command), run.env)
        if run.machine is not None:
            run.machine.version = version or ""
        notes = [f"its machine side goes to its executor: CODEX_EXEC_SERVER_URL={said}"]
        if version not in CHECKED_WITH:
            notes.append(f"codex {version or '(its version unknown)'}: its exec-server protocol was checked with "
                         f"{', '.join(CHECKED_WITH)} (experimental, it may differ)")
        args = ["-c", "features.shell_tool=false"] if run.machine is not None and run.machine.mcp_tools else []
        return args, {"CODEX_EXEC_SERVER_URL": url}, notes

    def machine_server(self, executor, machine: Machine) -> "ExecServer":
        return ExecServer(executor, machine)


_VERSIONS: Dict[Tuple[str, int, int], Optional[str]] = {}


def codex_version(command: List[str], env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """What `<command> --version` says ("codex-cli 0.169.1" -> "0.169.1"), once a command as its file is: asked again
    once that file changes (its size or time) -- `npm install -g` puts a new Codex in the old one's place, its path the
    same, and a process that started codex before goes on starting the new one; None where it cannot."""
    env = dict(os.environ if env is None else env)
    path = os.path.realpath(shutil.which(command[0], path=env.get("PATH")) or command[0]) if command else ""
    try:
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        key = (path, 0, 0)
    if key in _VERSIONS:
        return _VERSIONS[key]
    try:
        done = subprocess.run([*command, "--version"], env=env, capture_output=True, text=True, timeout=20,
                              stdin=subprocess.DEVNULL)
        m = re.search(r"(\d+\.\d+\.\d+)", done.stdout or "")
        found = m.group(1) if m else None
    except (OSError, subprocess.SubprocessError):
        found = None
    _VERSIONS[key] = found
    return found


def dict_of(value: Any) -> Dict[str, Any]:
    """`value` where it is an object, else an empty one."""
    return value if isinstance(value, dict) else {}


class Failed(Exception):
    """A call's JSON-RPC error: its code and words."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def path_of(uri: Any) -> str:
    """A `file:` URI's path (the protocol's paths are URIs; a bare absolute path is taken too)."""
    if not isinstance(uri, str) or not uri:
        raise Failed(BAD_PARAMS, "path: a file: URI")
    if uri.startswith("file:"):
        return unquote(urlsplit(uri).path) or "/"
    if os.path.isabs(uri):
        return uri
    raise Failed(BAD_PARAMS, f"not a file: URI: {uri}")


def uri_of(path: str) -> str:
    return "file://" + quote(path)


def refused(exc: ExecutorError, missing_as_not_found: bool = True) -> Failed:
    """An executor's refusal as the protocol's error: nothing there (or outside its folders, where nothing is to be
    found) -32004, any other -32600."""
    said = str(exc)
    if missing_as_not_found and re.search(r"no such (file|folder)|nothing there|outside", said):
        return Failed(NOT_FOUND, f"No such file or directory (os error 2): {said}")
    return Failed(INVALID, said)


def command_of(argv: List[str]) -> str:
    """A command vector as the executor's command line (it runs `bash -lc <line>`): `bash -lc X` (or sh's -c) is X."""
    if len(argv) == 3 and os.path.basename(argv[0]) in SHELLS and argv[1] in ("-c", "-lc"):
        return argv[2]
    return shlex.join(argv)


#: How long what the executor said of a walk's paths answers the rest of it (Known), in seconds.
BURST = 2.0
#: The most folders above one asked of at once (the executor's `stat` answers 64 at most).
MOST_UP = 48


class Known:
    """What the executor said lately of paths (its `stat`'s), each with when: what a metadata request is answered from,
    for BURST seconds -- a walk up the tree asked of in one call -- until forgotten (a write, a command, another
    executor)."""

    def __init__(self) -> None:
        self.said: Dict[str, Tuple[float, Dict[str, Any]]] = {}

    def get(self, path: str) -> Optional[Dict[str, Any]]:
        got = self.said.get(path)
        if got is None or time.monotonic() - got[0] > BURST:
            return None
        return got[1]

    def put(self, paths: List[str], stats: List[Any]) -> None:
        now = time.monotonic()
        for path, st in zip(paths, stats):
            if isinstance(st, dict):
                self.said[path] = (now, st)

    def forget(self) -> None:
        self.said.clear()


def walk_of(path: str) -> List[str]:
    """`path`, then the same name in each folder above it, to / (MOST_UP at most): Codex's walk up the tree."""
    name, folder = os.path.basename(path), os.path.dirname(path)
    out = [path]
    if not name:
        return out
    while len(out) < MOST_UP + 1:
        up = os.path.dirname(folder)
        if up == folder:
            break
        folder = up
        out.append(os.path.join(folder, name))
    return out


class Process:
    """A command of the connection's: Codex's id, the executor's, its chunks so far ([(seq, stream, bytes)]), its
    end."""

    def __init__(self, pid: str, eid: str, stream: str):
        self.pid, self.eid, self.stream = pid, eid, stream
        self.chunks: List[Tuple[int, str, bytes]] = []
        self.seq = 0
        self.code: Optional[int] = None
        self.exited = self.closed = False
        self.failure: Optional[str] = None
        self.changed = asyncio.Event()
        self.pump: Optional[asyncio.Task] = None

    def next(self) -> int:
        self.seq += 1
        return self.seq


class ExecServer:
    """Codex's exec-server for one agent, through its executor (module doc). `serve(ws)`: one connection, its commands
    its own."""

    def __init__(self, executor, machine: Machine):
        self.executor, self.machine = executor, machine

    async def serve(self, ws) -> None:
        """A connection served until it closes (aiohttp's WebSocketResponse, prepared): each request answered as it is
        done -- a long read never holds up another -- its commands stopped at its end."""
        conn = Connection(self.executor, self.machine, ws)
        tasks = set()
        try:
            async for frame in ws:
                if frame.type != 1:                  # aiohttp.WSMsgType.TEXT
                    if frame.type in (8, 256, 257, 258):     # close, closing, closed, error
                        break
                    continue
                task = asyncio.ensure_future(conn.take(frame.data))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        finally:
            for task in list(tasks):
                task.cancel()
            await conn.close()


class Connection:
    """What one connection keeps: its session, its commands, its open files."""

    def __init__(self, executor, machine: Machine, ws):
        self.executor, self.machine, self.ws = executor, machine, ws
        self.session = str(uuid.uuid4())
        self.processes: Dict[str, Process] = {}
        self.handles: Dict[str, str] = {}
        self._send = asyncio.Lock()
        self.where: Optional[Where] = None          # the executor's folder, learned at its first request
        self.known = Known()                         # what its `stat` said lately (metadata)
        self.batches = True                          # its executor answers `stat`'s `paths` (one before it does not)

    def path(self, uri: Any) -> str:
        """A path Codex gives (a file: URI) as the executor's: one in Codex's own folder, the same in the executor's."""
        path = path_of(uri)
        return self.where.there(path) if self.where is not None else path

    @property
    def cwd(self) -> str:
        return self.where.folder if self.where is not None and self.where.folder else self.machine.cwd

    async def send(self, message: Dict[str, Any]) -> None:
        import json
        async with self._send:
            if not self.ws.closed:
                await self.ws.send_str(json.dumps(message))

    async def notify(self, method: str, params: Dict[str, Any]) -> None:
        await self.send({"method": method, "params": params})

    async def take(self, data: str) -> None:
        import json
        try:
            message = json.loads(data)
        except ValueError:
            await self.send({"id": -1, "error": {"code": INVALID, "message": "not JSON"}})
            return
        if not isinstance(message, dict):
            return
        mid, method = message.get("id"), message.get("method")
        params = dict_of(message.get("params"))
        if method is None:
            return                                   # an answer to nothing it asked
        if mid is None:
            if method != "initialized":
                await self.send({"id": -1, "error": {"code": INVALID, "message": f"unexpected notification {method}"}})
            return
        try:
            if self.where is None:
                self.where = await Where.learn(self.executor, self.machine.cwd)
            try:
                result = await self.answer(method, params)
            except Moved as moved:                   # another executor serves it now: the request answered there
                self.where = moved.where
                self.known.forget()
                result = await self.answer(method, params)
        except Failed as exc:
            await self.send({"id": mid, "error": {"code": exc.code, "message": str(exc)}})
        except (ExecutorError, Moved) as exc:
            await self.send({"id": mid, "error": {"code": INTERNAL, "message": str(exc)}})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - a call's own trouble, its error
            await self.send({"id": mid, "error": {"code": INTERNAL, "message": f"{type(exc).__name__}: {exc}"}})
        else:
            await self.send({"id": mid, "result": result})

    async def call(self, tool: str, **args: Any) -> Any:
        """The executor's `tool`; Moved where its refusal says another executor serves the agent now (Where's
        `again`)."""
        try:
            return await self.executor.call(tool, {**args, "at": self.where.at if self.where is not None else None})
        except ExecutorError as exc:
            moved = await self.where.again(self.executor, exc, args) if self.where is not None else None
            if moved is not None:
                raise Moved(moved) from exc
            raise

    def info(self) -> Dict[str, Any]:
        return {"shell": {"name": "bash", "path": "/bin/bash"}, "executorVersion": self.machine.version or "0.0.0",
                "cwd": uri_of(self.cwd)}

    async def answer(self, method: str, p: Dict[str, Any]) -> Any:
        if method == "initialize":                # (no `capabilities`: Codex asks fs/getMetadataBatch, and
            # environmentConfig/read, only of a server announcing them -- one to announce is one to answer)
            return {"sessionId": self.session, "environmentInfo": self.info()}
        if method == "environment/info":
            return self.info()
        if method == "environmentConfig/read":
            home = os.path.expanduser("~")
            empty = {"layers": [], "cloudInsertionIndex": 0}
            return {"userHomeDir": uri_of(home), "codexHomeDir": uri_of(os.path.join(home, ".codex")),
                    "hostname": None, "config": empty, "requirements": empty}
        if not self.machine.own_tools and method in TURNED_OFF:
            if self.machine.mcp_tools:
                action, tools = ("exec_command", f"`{self.machine.prefix}run`") if method == "process/start" else (
                    "apply_patch", f"`{self.machine.prefix}edit` or `{self.machine.prefix}write`"
                )
                raise Failed(INVALID, f"{action} is disabled here. Use {tools} on the ag-apps MCP server.")
            exec_name = self.machine.exec_name     # (a program's object by the name its agent was told: RENAME.md, C1)
            obj = "lighthouse" if message_types.EXEC_NOW in exec_name else "galaxia"
            raise Failed(INVALID, TURNED_OFF[method].format(exec=exec_name, obj=obj))
        if method.startswith("process/"):
            return await self.process(method, p)
        if method.startswith("fs/"):
            return await self.fs(method, p)
        raise Failed(NO_METHOD, f"{method}: not served here")

    # -- processes

    def _process(self, p: Dict[str, Any]) -> Optional[Process]:
        return self.processes.get(str(p.get("processId") or ""))

    async def process(self, method: str, p: Dict[str, Any]) -> Any:
        if method == "process/start":
            self.known.forget()                      # (what a command changes)
            return await self.start(p)
        proc = self._process(p)
        if method == "process/read":
            if proc is None:
                raise Failed(INVALID, f"unknown process {p.get('processId')}")
            return await self.read(proc, p)
        if method == "process/write":
            if proc is None or proc.exited:
                return {"status": "unknownProcess"}
            data = base64.b64decode(p.get("chunk") or "")
            await self.call("input", id=proc.eid, text=data.decode("utf-8", "replace"))
            return {"status": "accepted"}
        if method in ("process/terminate", "process/signal"):
            if proc is None or proc.exited:
                return {"running": False} if method == "process/terminate" else {}
            try:
                await self.call("stop", id=proc.eid)
            except ExecutorError:
                pass
            return {"running": True} if method == "process/terminate" else {}
        raise Failed(NO_METHOD, f"{method}: not served here")

    async def start(self, p: Dict[str, Any]) -> Dict[str, Any]:
        pid = str(p.get("processId") or "")
        argv = p.get("argv")
        if not pid or not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
            raise Failed(BAD_PARAMS, "processId and a non-empty argv, please")
        if pid in self.processes:
            raise Failed(INVALID, f"process {pid} already exists")
        cwd = self.path(p.get("cwd")) if p.get("cwd") else self.cwd
        env = dict(self.machine.env)
        env.update({str(k): str(v) for k, v in dict_of(dict_of(p.get("envPolicy")).get("set")).items()})
        env.update({str(k): str(v) for k, v in dict_of(p.get("env")).items()})
        tty = bool(p.get("tty"))
        try:
            got = await again(lambda: self.call("run", command=command_of(argv), cwd=cwd, env=env or None,
                                                background=True, stdin=tty or bool(p.get("pipeStdin")),
                                                followed=True, call=f"codex:{self.session}:{pid}"))
        except ExecutorError as exc:
            raise refused(exc, missing_as_not_found=False) from None
        proc = self.processes[pid] = Process(pid, str(got.get("id")), "pty" if tty else "stdout")
        proc.pump = asyncio.ensure_future(self.pump(proc))
        return {"processId": pid, "sandboxType": "none"}

    async def pump(self, proc: Process) -> None:
        """Its output, as it comes, into notifications and its chunks; then its end."""
        after = 0
        while True:
            try:
                got = await again(lambda: self.call("output", id=proc.eid, after=after, wait=PUMP_WAIT))
            except ExecutorError as exc:
                proc.failure = str(exc)
                break
            text = got.get("output") or ""
            if text:
                data = text.encode("utf-8")
                seq = proc.next()
                proc.chunks.append((seq, proc.stream, data))
                await self.notify("process/output", {"processId": proc.pid, "seq": seq, "stream": proc.stream,
                                                     "chunk": base64.b64encode(data).decode("ascii")})
                proc.changed.set()
            after = int(got.get("next") or after)
            if got.get("code") is not None:
                proc.code = int(got["code"])
                break
        proc.exited = True
        await self.notify("process/exited", {"processId": proc.pid, "seq": proc.next(),
                                             "exitCode": proc.code if proc.code is not None else -1,
                                             "sandboxDenied": False})
        proc.closed = True
        await self.notify("process/closed", {"processId": proc.pid, "seq": proc.next()})
        proc.changed.set()

    async def read(self, proc: Process, p: Dict[str, Any]) -> Dict[str, Any]:
        after = p.get("afterSeq")
        after = int(after) if isinstance(after, int) else 0
        most = int(p.get("maxBytes") or READ_MOST)
        wait = max(0, int(p.get("waitMs") or 0)) / 1000

        def newer():
            return [c for c in proc.chunks if c[0] > after]
        if not newer() and not proc.exited and wait:
            proc.changed.clear()
            try:
                await asyncio.wait_for(proc.changed.wait(), wait)
            except asyncio.TimeoutError:
                pass
        chunks, size = [], 0
        for seq, stream, data in newer():
            if chunks and size + len(data) > most:
                break
            chunks.append({"seq": seq, "stream": stream, "chunk": base64.b64encode(data).decode("ascii")})
            size += len(data)
        shown_all = len(chunks) == len(newer())
        return {"chunks": chunks, "nextSeq": (chunks[-1]["seq"] if chunks else max(after, 0)) + 1,
                "exited": proc.exited and shown_all, "exitCode": proc.code if proc.exited and shown_all else None,
                "closed": proc.closed and shown_all, "failure": proc.failure, "sandboxDenied": False}

    # -- files

    async def fs(self, method: str, p: Dict[str, Any]) -> Any:
        try:
            return await self._fs(method, p)
        except ExecutorError as exc:
            raise refused(exc, missing_as_not_found=method in (
                "fs/readFile", "fs/getMetadata", "fs/readDirectory", "fs/remove", "fs/open", "fs/canonicalize",
                "fs/copy")) from None

    async def metadata(self, path: str) -> Dict[str, Any]:
        """The executor's `stat` of `path`: from what it said lately (Known), else asked of it and of the same name in
        each folder above at once (walk_of) -- ExecutorError as its refusal of `path` alone."""
        st = self.known.get(path)
        if st is None and self.batches:
            asked = walk_of(path)
            try:
                got = await self.call("stat", paths=asked)
            except ExecutorError as exc:             # an executor of before `paths` asks for a path
                if "a path, please" in str(exc):
                    self.batches = False
                got = None
            if isinstance(got, dict) and isinstance(got.get("stats"), list):
                self.known.put(asked, got["stats"])
                st = got["stats"][0] if got["stats"] and isinstance(got["stats"][0], dict) else None
        if isinstance(st, dict) and st.get("refused") and self.where is not None and self.where.holds(path):
            st = None                                # its own folder's refused: asked alone, as a move would say (call)
        if st is None:
            st = await self.call("stat", path=path)
        if isinstance(st, dict) and st.get("refused"):
            raise ExecutorError(str(st["refused"]))
        return st

    async def _fs(self, method: str, p: Dict[str, Any]) -> Any:
        if method in ("fs/writeFile", "fs/createDirectory", "fs/remove", "fs/copy"):
            self.known.forget()
        if method == "fs/getMetadata":
            st = await self.metadata(self.path(p.get("path")))
            if not st.get("exists"):
                raise Failed(NOT_FOUND, "No such file or directory (os error 2)")
            kind = st.get("points_to") if st.get("type") == "link" and p.get("followSymlinks") is not False \
                else st.get("type")
            ms = int(float(st.get("mtime") or 0) * 1000)
            return {"isDirectory": kind == DIRECTORY, "isFile": kind == "file", "isSymlink": st.get("type") == "link",
                    "size": int(st.get("size") or 0), "createdAtMs": ms, "modifiedAtMs": ms}
        if method == "fs/readFile":
            return {"dataBase64": await self._bytes(self.path(p.get("path")))}
        if method == "fs/writeFile":
            await self.call("write", path=self.path(p.get("path")), content=p.get("dataBase64") or "", encoding="base64")
            return {}
        if method == "fs/createDirectory":
            await self.call("mkdir", path=self.path(p.get("path")))
            return {}
        if method == "fs/readDirectory":
            got = await self.call("list", path=self.path(p.get("path")))
            return {"entries": [{"fileName": e.get("name"), "isDirectory": e.get("type") == DIRECTORY,
                                 "isFile": e.get("type") == "file"} for e in got.get("entries") or []]}
        if method == "fs/remove":
            try:
                await self.call("remove", path=self.path(p.get("path")), recursive=bool(p.get("recursive")))
            except ExecutorError as exc:
                if p.get("force") and refused(exc).code == NOT_FOUND:
                    return {}
                raise
            return {}
        if method == "fs/copy":
            src, dst = self.path(p.get("sourcePath")), self.path(p.get("destinationPath"))
            if p.get("recursive"):
                got = await self.call("run", command=f"cp -R -- {shlex.quote(src)} {shlex.quote(dst)}",
                                      cwd=self.cwd, timeout=600)
                if got.get("code"):
                    raise Failed(INVALID, str(got.get("output") or "cp failed").strip())
            else:
                await self.call("write", path=dst, content=await self._bytes(src), encoding="base64")
            return {}
        if method == "fs/canonicalize":
            path = self.path(p.get("path"))
            q = shlex.quote(path)
            got = await self.call("run", cwd=self.cwd, timeout=30, command=(
                f"realpath -- {q} 2>/dev/null || python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' {q}"))
            out = str(got.get("output") or "").strip()
            if got.get("code") or not out:
                raise Failed(NOT_FOUND, "No such file or directory (os error 2)")
            return {"path": uri_of(out.splitlines()[-1])}
        if method == "fs/open":
            handle, path = str(p.get("handleId") or ""), self.path(p.get("path"))
            if (p.get("mode") or "read") != "read":
                raise Failed(INVALID, "writing handles are not offered (fileWriteStreaming)")
            st = await self.metadata(path)
            if not st.get("exists"):
                raise Failed(NOT_FOUND, "No such file or directory (os error 2)")
            self.handles[handle] = path
            return {"handleId": handle}
        if method == "fs/readBlock":
            path = self.handles.get(str(p.get("handleId") or ""))
            if path is None:
                raise Failed(INVALID, "unknown handle")
            offset, length = int(p.get("offset") or 0), int(p.get("len") or 0)
            got = await self.call("read", path=path, offset=offset, length=length)
            data = self._decoded(got)
            return {"chunk": base64.b64encode(data).decode("ascii"),
                    "eof": offset + len(data) >= int(got.get("size") or 0)}
        if method == "fs/close":
            self.handles.pop(str(p.get("handleId") or ""), None)
            return {}
        raise Failed(NO_METHOD, f"{method}: not served here")

    @staticmethod
    def _decoded(got: Dict[str, Any]) -> bytes:
        content = got.get("content") or ""
        return base64.b64decode(content) if got.get("encoding") == "base64" else str(content).encode("utf-8")

    async def _bytes(self, path: str) -> str:
        """A whole file, base64."""
        return base64.b64encode(self._decoded(await self.call("read", path=path))).decode("ascii")

    async def close(self) -> None:
        """Its commands that still run stopped, their pumps ended."""
        for proc in list(self.processes.values()):
            if not proc.exited:
                try:
                    await self.executor.call("stop", {"id": proc.eid})
                except ExecutorError:
                    pass
            if proc.pump is not None:
                proc.pump.cancel()
        self.processes.clear()
