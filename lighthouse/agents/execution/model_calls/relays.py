"""The hook servers -- the relays -- a harness's launch starts (Claude Code's, codex's, agy's: a harness class's `hook`):
the relay (relay.py) running the harness's hook, `python -m lighthouse.agents.execution.model_calls.relay --hook <its
hook> --port P --upstream U`, each relaying to one upstream,
detached so that it outlives the run that started it and later runs share it: one per harness kind and upstream, on
the first free port from the harness's `port` setting.

Where this process holds its processes through the supervisor (the agent service: lighthouse/core/clients/supervisor.py's
`current`), a hook server is a service declared as it is wanted (`declared`: core/services' Service "hook-<port>", its
command line the relay's, answering once its port takes a connection), started through `ensure`, started again by the
supervisor if it dies, and stopped through the supervisor alone: what it is -- its hook, upstream, port, log folder,
options and trace root -- is its labels there (kind "hook_server"), by which a run finds the live one with its hook and
upstream, or declares one. Its hooks reach the home's context service (LIGHTHOUSE_CONTEXT_SOCKET, in what it runs in);
its output is in <home>/agents/logs/hook_servers/<port>.log.

With no supervisor (a test's agent service alone, a harness run in a terminal of its own), it is started detached --
so that it outlives the run that started it and later runs share it -- and recorded in the home's run/hook_servers/
<port>.json (its pid, port, upstream and hook). (A record of one the supervisor ran before step 22.3 was read until
`lighthouse restart --hooks` declared it again, until step 22.5b's full restart ended them all; an older ag's record, which
named a module to run, is not read either.)
"""

import base64
import json
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from lighthouse.core.clients import supervisor as sv
from lighthouse.core.services import Service

from lighthouse.utils.processes import running

#: What a hook server runs: the relay, given the harness's hook. (Before step 22.5a it was
#: lighthouse.agents.context.hook_server.hook_server, a forwarder here until step 22.5b's full restart.)
SERVER = "lighthouse.agents.execution.model_calls.relay"
KIND = "hook_server"                   # its kind, among the supervisor's labels
#: What a hook server serves besides its relay (its `--routes`): the translations of agents' machine tools into their
#: executors' (machines.py: /x/<agent>/mcp, /x/<agent>/exec), for the agents a launch gave an executor.
ROUTES = ("lighthouse.agents.execution.model_calls.machines:add_routes",)
#: The folder that holds lighthouse/ (launching.py's REPO): a relay runs from it, this checkout first on its PYTHONPATH.
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
STOP_WAIT = 10.0


@dataclass
class HookServer:
    port: int
    pid: int
    upstream: str
    hook: str                       # the hook it runs, e.g. lighthouse.agents.execution.harnesses.codex.hook:CodexHook
    log_dir: str = ""
    options: Dict[str, str] = field(default_factory=dict)   # its --option KEY=VALUE, e.g. the adaptor
    trace_root: str = ""            # its --trace-root: every model call traced there (trace.py)
    supervised: str = ""            # its name in the supervisor that runs it, if one does (module doc)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"


def config_part(folder: str) -> str:
    """A hook server URL's part naming the harness's own folder for a run (its config folder, where the hook finds its
    record of each session): /c/<the path, base64url-encoded, unpadded> -- the hook server's `config_of` reads it."""
    return "/c/" + base64.urlsafe_b64encode(folder.encode()).decode().rstrip("=")


def _detached(breakaway: bool = True) -> dict:
    """Popen's options for a process that outlives the run that started it. POSIX: a session of its own.
    Windows ignores start_new_session; there it gets no console (so closing the terminal, or Ctrl-C in it, does
    not end it), a process group of its own and, with `breakaway`, leaves the job ag runs in: the launcher pip
    installs as ag.exe puts its python in a job that is killed when ag.exe exits."""
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        if breakaway:
            flags |= subprocess.CREATE_BREAKAWAY_FROM_JOB
        return {"creationflags": flags}
    return {"start_new_session": True}


def _listening(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


class HookServers:
    """The hook servers ag started under the home `home`."""

    def __init__(self, home: str):
        self.home = home
        from lighthouse.core import home as homes
        self.directory = homes.hook_records(home)                   # the records (run/hook_servers/)
        self.logs = os.path.join(home, "agents", "logs", "hook_servers")    # their output

    def log(self, port: int) -> str:
        return os.path.join(self.logs, f"{port}.log")

    def running(self) -> List[HookServer]:
        """The hook servers running: the supervisor's, as its labels say (where this process is its client), and those
        recorded in run/hook_servers/ (started with no supervisor); the records of the others are removed."""
        found = self.supervised()
        ports = {s.port for s in found}
        d = self.directory
        if not os.path.isdir(d):
            return found
        for name in sorted(os.listdir(d)):
            if not name.endswith(".json"):
                continue
            p = os.path.join(d, name)
            try:
                with open(p, encoding="utf-8") as fh:
                    server = HookServer(**json.load(fh))
            except (OSError, ValueError, TypeError):
                continue
            if server.port in ports:
                continue                              # (declared since: its labels say what it is)
            if running(server.pid):
                found.append(server)
            else:
                os.remove(p)
        return found

    def supervised(self) -> List[HookServer]:
        """The hook servers declared through the supervisor this process is a client of, running, as its labels say;
        [] where it is none's."""
        client = sv.current()
        if client is None:
            return []
        try:
            listed = client.list()
        except sv.Refused:
            return []
        out: List[HookServer] = []
        for p in listed:
            labels = p.get("labels") or {}
            if labels.get("kind") != KIND or labels.get("process") != "service" or p.get("state") == "exited":
                continue
            out.append(HookServer(int(labels["port"]), int(p.get("pid") or 0), str(labels["upstream"]),
                                  str(labels["hook"]), str(labels.get("log_dir") or ""),
                                  dict(labels.get("options") or {}), str(labels.get("trace_root") or ""),
                                  supervised=str(p["name"])))
        return out


    def of(self, hook: str) -> List[HookServer]:
        """The running hook servers one harness's `hook` started. Every harness's are recorded in the same directory,
        so a launcher's `ag status` and `ag stop` take only these."""
        return [s for s in self.running() if s.hook == hook]

    def status(self, hook: str) -> List[str]:
        """`ag status`: `hook`'s hook servers, one line each."""
        return [f"hook server :{s.port}  pid {s.pid}  -> {s.upstream}"
                + (f"  logs {s.log_dir}" if s.log_dir else "")
                + f"  output {self.log(s.port)}"
                for s in self.of(hook)]

    def serving(self, hook: str, upstream: str, port: int, dry_run: bool, looped: str, log_dir: str = "",
                options: Optional[Dict[str, str]] = None, **start) -> Tuple[str, bool]:
        """A launcher's hook server for `hook` relaying to `upstream` -> (its URL, whether it runs): in a dry run, the
        one found, else where one would start (`port`), none started; otherwise the one found or started (`start`'s
        other arguments: trace_root, thread_headers). LaunchError (`looped`, what to say) when `upstream` is itself a
        hook server ag started -- the harness pointed at one already -- or when it does not start."""
        from lighthouse.agents.execution.harnesses.launching import LaunchError   # (the harnesses' launchers import this module)
        if dry_run:
            found = self.find(hook, upstream, log_dir, options, start.get("trace_root", ""))
            return (found.url, True) if found else (f"http://127.0.0.1:{port}", False)
        if any(upstream == s.url for s in self.running()):
            raise LaunchError(looped)
        try:
            return self.start(hook, upstream, port, log_dir, options, **start).url, True
        except RuntimeError as exc:
            raise LaunchError(str(exc)) from exc

    def stop_all(self, hook: str) -> List[str]:
        """`ag stop`: `hook`'s hook servers stopped, one line each -- but one the home's supervisor runs, which only
        that supervisor stops (`lighthouse stop --all`), where this process is not its client."""
        stopped = []
        for s in self.of(hook):
            if s.supervised and sv.current() is None:
                stopped.append(f"the hook server :{s.port} (-> {s.upstream}) is the supervisor's: lighthouse stop --all "
                               f"stops it")
                continue
            self.stop(s)
            stopped.append(f"stopped the hook server :{s.port} (-> {s.upstream})")
        return stopped

    def find(self, hook: str, upstream: str, log_dir: str = "",
             options: Optional[Dict[str, str]] = None, trace_root: str = "") -> Optional[HookServer]:
        """The live hook server of `hook`, relaying to `upstream` (with that log folder, options and trace root), if
        one runs and its port answers."""
        for server in self.running():
            if (server.hook, server.upstream, server.log_dir, server.options, server.trace_root) == \
                    (hook, upstream, log_dir, dict(options or {}), trace_root) and _listening(server.port):
                return server
        return None


    def start(self, hook: str, upstream: str, port: int, log_dir: str = "",
              options: Optional[Dict[str, str]] = None, timeout: float = 15.0,
              trace_root: str = "", thread_headers: Sequence[str] = ("thread-id", "session-id")) -> HookServer:
        """The live hook server `hook` runs, relaying to `upstream`, started if
        there is none. With `trace_root`, it traces every model call there, each under the thread
        the first of `thread_headers` it carries names (codex's, by default)."""
        options = dict(options or {})
        server = self.find(hook, upstream, log_dir, options, trace_root)
        if server:
            return server
        taken = {s.port for s in self.running()}
        while port in taken or not _free(port):
            port += 1
        os.makedirs(self.directory, exist_ok=True)
        os.makedirs(self.logs, exist_ok=True)
        log = self.log(port)
        client = sv.current()
        if client is not None:
            return self._supervised(client, port, upstream, hook, log_dir, options, trace_root, thread_headers,
                                    timeout)
        argv = [os.environ.get("LIGHTHOUSE_PYTHON") or sys.executable, "-m", SERVER,
                *arguments(hook, upstream, port, log_dir, options, trace_root, thread_headers)]
        env = {**os.environ, "LIGHTHOUSE_HOME": self.home,
               "PYTHONPATH": os.pathsep.join(p for p in (REPO, os.environ.get("PYTHONPATH")) if p)}
        with open(log, "ab") as out:
            try:
                proc = subprocess.Popen(argv, cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=subprocess.STDOUT, **_detached())
            except PermissionError:          # Windows: a job that may not be left
                proc = subprocess.Popen(argv, cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                        stderr=subprocess.STDOUT, **_detached(breakaway=False))
        server = HookServer(port, proc.pid, upstream, hook, log_dir, options, trace_root)
        with open(os.path.join(self.directory, f"{port}.json"), "w", encoding="utf-8") as fh:
            json.dump(asdict(server), fh)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                os.remove(os.path.join(self.directory, f"{port}.json"))
                raise RuntimeError(f"the hook server did not start (exit {proc.returncode}); "
                                   f"the end of {log}:\n{_tail(log)}")
            if _listening(port):
                return server
            time.sleep(0.1)
        raise RuntimeError(f"the hook server did not listen on :{port} within {timeout:.0f}s; see {log}")


    def declared(self, port: int, upstream: str, hook: str, log_dir: str = "",
                 options: Optional[Dict[str, str]] = None, trace_root: str = "",
                 thread_headers: Sequence[str] = ("thread-id", "session-id")) -> Service:
        """A hook server as core/services runs it (module doc): "hook-<port>", the relay's command line, its labels
        what it is, answering once its port takes a connection, restarted always, its output in its log."""
        options = dict(options or {})
        return Service(f"hook-{port}", SERVER, "", restart="always", stop_wait=STOP_WAIT, log=self.log(port),
                       labels={"kind": KIND, "hook": hook, "upstream": upstream, "port": port, "log_dir": log_dir,
                               "options": options, "trace_root": trace_root,
                               "thread_headers": list(thread_headers)},
                       argv=tuple(arguments(hook, upstream, port, log_dir, options, trace_root, thread_headers)),
                       env={"PYTHONPATH": os.pathsep.join(p for p in (REPO, os.environ.get("PYTHONPATH")) if p)},
                       cwd=REPO, answers=f"port:{port}", start_wait=15.0)

    def _supervised(self, client: "sv.Client", port: int, upstream: str, hook: str, log_dir: str,
                    options: Dict[str, str], trace_root: str, thread_headers: Sequence[str],
                    timeout: float) -> HookServer:
        """The hook server declared and ensured through the supervisor (module doc), waited for until it listens."""
        from lighthouse.core.services import ensure
        declared = self.declared(port, upstream, hook, log_dir, options, trace_root, thread_headers)
        try:
            got = ensure(declared, self.home, client, env=sv.without_own(dict(os.environ)), wait=timeout)
        except sv.Refused as exc:
            raise RuntimeError(f"the supervisor did not start the hook server: {exc}") from None
        if not got.answers:
            raise RuntimeError(f"the hook server did not start: {got.said}; the end of {self.log(port)}:\n"
                               f"{_tail(self.log(port))}")
        return HookServer(port, got.pid or 0, upstream, hook, log_dir, options, trace_root, supervised=declared.name)

    def declare_again(self, client: "sv.Client") -> List[str]:
        """`lighthouse restart --hooks`: each hook server the supervisor runs started again on the code on disk, from its
        declaration -> each one's name."""
        from lighthouse.core.services import restart
        done: List[str] = []
        for p in client.list():
            labels = p.get("labels") or {}
            if labels.get("kind") != KIND or p.get("state") not in ("running", "waiting"):
                continue
            port = int(labels.get("port") or 0)
            if labels.get("process") == "service":
                declared = self.declared(port, str(labels["upstream"]), str(labels["hook"]),
                                         str(labels.get("log_dir") or ""), dict(labels.get("options") or {}),
                                         str(labels.get("trace_root") or ""),
                                         tuple(labels.get("thread_headers") or ("thread-id", "session-id")))
            else:
                client.restart(str(p["name"]))      # (what it is not known: started again as it was)
                done.append(str(p["name"]))
                continue
            restart(declared, self.home, client, env=sv.without_own(dict(os.environ)))
            done.append(declared.name)
        return done

    def stop(self, server: HookServer) -> None:
        if server.supervised:                 # the supervisor's: stopped there, or not at all
            client = sv.current()
            if client is not None:
                try:
                    client.stop(server.supervised)
                    client.wait(server.supervised, STOP_WAIT)
                    client.collect(server.supervised)
                except sv.Refused:
                    pass
            try:
                os.remove(os.path.join(self.directory, f"{server.port}.json"))
            except FileNotFoundError:
                pass
            return
        try:
            os.kill(server.pid, signal.SIGTERM)
        except OSError:                      # gone already (on Windows a bare OSError, not ProcessLookupError)
            pass
        for _ in range(50):
            if not running(server.pid):
                break
            time.sleep(0.1)
        try:
            os.remove(os.path.join(self.directory, f"{server.port}.json"))
        except FileNotFoundError:
            pass


def arguments(hook: str, upstream: str, port: int, log_dir: str = "", options: Optional[Dict[str, str]] = None,
              trace_root: str = "", thread_headers: Sequence[str] = ("thread-id", "session-id")) -> List[str]:
    """A hook server's command line, after its module."""
    argv = ["--hook", hook, "--port", str(port), "--upstream", upstream]
    if log_dir:
        argv += ["--log-dir", log_dir]
    if trace_root:
        argv += ["--trace-root", trace_root, *[x for h in thread_headers for x in ("--thread-header", h)]]
    argv += [x for spec in ROUTES for x in ("--routes", spec)]
    return argv + [x for k, v in (options or {}).items() for x in ("--option", f"{k}={v}")]


def _tail(path: str, n: int = 15) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-n:])
    except OSError:
        return ""
