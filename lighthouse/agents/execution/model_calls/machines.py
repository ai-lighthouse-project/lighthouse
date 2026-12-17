"""The relay's routes for agents' machine tools (DESIGN.md, "Step 23": agents' tools run by apps): where a harness whose
agent has an executor is pointed (its machine part's `machine_launch`), each the harness's translation of its own
machine tools into the executor's, for the agent its launch registered (harnesses/executor.py's `registered`: the
executor's tool server, the tools' prefix, the agent's folder).

    /x/<agent>/mcp     MCP's streamable HTTP, each JSON-RPC message POSTed and answered with JSON (a batch, a list):
                       the harness's stand-ins (Claude Code's), one server an agent, kept while its registration is
                       the same -- what it keeps (each file's sha256 as last read, its shell's folder, its background
                       commands) is the agent's, as the harness's own process keeps it
    /x/<agent>/exec    a WebSocket, the harness's own protocol (Codex's exec-server): a server a connection, its
                       commands its own
    /x/<agent>/shell   a command typed with ! (Claude Code runs those itself, through CLAUDE_CODE_SHELL_PREFIX: its
                       bang.py POSTs {command, cwd}): run by the executor, answered with a line of JSON at a time as it
                       runs -- {out} as its output comes, then {code, cwd} (or {error, code}); stopped where the client
                       goes (the harness's `machine_shell`)

An agent with no registration, or whose harness has no route of that kind, is answered 404. The executor's tools are
called through Executor, each call carrying the agent's run token as a bearer header -- the tool server is the agent's
own MCP server on the platform, which refuses a call made as an agent without its run's token -- and its commands given
it in their environment. Which token (step 32.3b1: the relay keeps none): the one the route's call carries (`presented`:
its bearer header -- Claude Code's stand-ins and its ! shell -- else `?run_token=` in its url -- Codex's
CODEX_EXEC_SERVER_URL); else, for a run launched before 32.3b1 (its harness sends none on these routes), the one its
registration was written with (32.2b-32.3a); else none, and the platform answers as its rule says (a run on the old
rule, until it is started again: answered; any other: refused). That fallback goes once no run launched before 32.3b1
is live (DESIGN.md, 32.3b1). The relay is given these routes by its command line (`--routes
lighthouse.agents.execution.model_calls.machines:add_routes`, relays.py's ROUTES): it knows HTTP alone."""

import asyncio
import itertools
import json
import os
from dataclasses import replace
from typing import Any, Dict, Optional, Tuple

from aiohttp import ClientSession, ClientTimeout, web

from lighthouse.agents.execution.harnesses.executor import AGENT, ExecutorError, Machine, registered, result_of
from lighthouse.agents.model.agent import RUN_TOKEN_VAR
from lighthouse.utils import run_token

#: How long a call to the executor may take at most: its longest command (600 s), and then some.
CALL_WAIT = 900.0


class Executor:
    """The executor's tools, called through an MCP endpoint over HTTP (`url`, its tools named `prefix` + the tool's):
    each `tools/call` POSTed and answered with JSON (the platform's MCP server for agents: connections/mcp/mcp.ts),
    carrying the agent's run token (`token`) as a bearer header. `session`: an aiohttp ClientSession to call with (one
    is made, and closed with `close`, when none is given)."""

    def __init__(self, url: str, prefix: str, session: Optional[ClientSession] = None, token: Optional[str] = None):
        self.url, self.prefix, self.token = url, prefix, token
        self._session = session
        self._own = session is None
        self._ids = itertools.count(1)

    @classmethod
    def of(cls, machine: Machine) -> "Executor":
        """The executor's tools of `machine` (an agent's registration, as `carrying` made it for a call), called with
        the run's token its `env` has (RUN_TOKEN_VAR), where it has one."""
        return cls(machine.url, machine.prefix, token=machine.env.get(RUN_TOKEN_VAR) or None)

    async def call(self, tool: str, args: Dict[str, Any]) -> Any:
        """The executor's `tool` called with `args` (None values left out) -> its answer, its JSON read (its text where
        it is not JSON). ExecutorError: its refusal, or no answer."""
        message = {"jsonrpc": "2.0", "id": next(self._ids), "method": "tools/call",
                   "params": {"name": self.prefix + tool, "arguments": {k: v for k, v in args.items() if v is not None}}}
        if self._session is None:
            self._session = ClientSession(timeout=ClientTimeout(total=CALL_WAIT))
        try:
            headers = {"Accept": "application/json, text/event-stream",
                       **({run_token.HEADER: run_token.bearer(self.token)} if self.token else {})}
            async with self._session.post(self.url, json=message, headers=headers) as answer:
                raw = await answer.read()
                status = answer.status
        except (OSError, asyncio.TimeoutError) as exc:
            raise ExecutorError(f"the executor could not be reached ({type(exc).__name__}: {exc})") from None
        except Exception as exc:  # noqa: BLE001 - aiohttp's own errors: no answer
            raise ExecutorError(f"the executor could not be reached ({type(exc).__name__}: {exc})") from None
        try:
            got = json.loads(raw)
        except ValueError:
            raise ExecutorError(f"the executor's endpoint answered {status}, not JSON") from None
        if not isinstance(got, dict):
            raise ExecutorError(f"the executor's endpoint answered {status}: {str(got)[:200]}")
        if got.get("error"):
            error = got["error"]
            raise ExecutorError(str(error.get("message") if isinstance(error, dict) else error))
        return result_of(got.get("result"))

    async def close(self) -> None:
        if self._own and self._session is not None:
            session, self._session = self._session, None
            await session.close()


def presented(request: web.Request) -> Optional[str]:
    """The run token a call of the routes carries (module doc): its bearer header, else `?run_token=` in its url."""
    return run_token.of_header(request.headers.get(run_token.HEADER)) or request.query.get(run_token.QUERY) or None


def carrying(machine: Machine, token: Optional[str]) -> Machine:
    """`machine` as a call of its agent is served (module doc): its `env` given the token the call carries, else the
    one its registration holds (a run launched before 32.3b1), else none."""
    env = dict(machine.env)
    if token:
        env[RUN_TOKEN_VAR] = token
    return replace(machine, other_folders=list(machine.other_folders), env=env)


class Machines:
    """The routes' state for the home `home` (the relay's LIGHTHOUSE_HOME): each agent's translation and executor."""

    def __init__(self, home: str):
        self.home = home
        self._mcp: Dict[str, Tuple[Dict[str, Any], Any, Executor]] = {}

    def _machine(self, request: web.Request, kind: str) -> Tuple[Machine, Any]:
        agent = request.match_info.get("agent", "")
        machine = registered(self.home, agent) if AGENT.match(agent) else None
        if machine is None:
            raise web.HTTPNotFound(text=f"no executor for agent {agent}: its launch gave it none")
        machine = carrying(machine, presented(request))
        from lighthouse.agents.execution.harnesses import registry
        h = registry.harness(machine.harness, self.home)
        if h is None or h.machine_route != kind:
            raise web.HTTPNotFound(text=f"{machine.harness or 'its harness'} has no {kind} translation")
        return machine, h

    async def stand_ins(self, request: web.Request) -> Any:
        """The agent's MCP translation: kept while its registration, and the token its calls carry, are the same (a
        run started again carries another: its translation made anew)."""
        machine, h = self._machine(request, "mcp")
        held = self._mcp.get(machine.agent)
        if held is not None and held[0] == machine.as_dict():
            return held[1]
        if held is not None:
            await held[2].close()
        executor = Executor.of(machine)
        server = h.machine_server(executor, machine)
        self._mcp[machine.agent] = (machine.as_dict(), server, executor)
        return server

    async def mcp(self, request: web.Request) -> web.StreamResponse:
        if request.method == "DELETE":
            return web.Response(status=200)
        if request.method != "POST":
            return web.Response(status=405, headers={"Allow": "POST"}, text="POST JSON-RPC messages")
        server = await self.stand_ins(request)
        try:
            body = json.loads(await request.read() or b"null")
        except ValueError:
            return web.json_response({"jsonrpc": "2.0", "id": None,
                                      "error": {"code": -32700, "message": "not JSON"}}, status=400)
        if isinstance(body, list):
            answers = [a for a in [await server.handle(m) for m in body] if a is not None]
            return web.json_response(answers) if answers else web.Response(status=202)
        answer = await server.handle(body)
        return web.json_response(answer) if answer is not None else web.Response(status=202)

    async def exec(self, request: web.Request) -> web.StreamResponse:
        machine, h = self._machine(request, "exec")
        ws = web.WebSocketResponse(max_msg_size=1 << 28, heartbeat=30)
        await ws.prepare(request)
        executor = Executor.of(machine)
        try:
            await h.machine_server(executor, machine).serve(ws)
        finally:
            await executor.close()
            await ws.close()
        return ws

    async def shell(self, request: web.Request) -> web.StreamResponse:
        agent = request.match_info.get("agent", "")
        machine = registered(self.home, agent) if AGENT.match(agent) else None
        if machine is None:
            raise web.HTTPNotFound(text=f"no executor for agent {agent}: its launch gave it none")
        machine = carrying(machine, presented(request))
        from lighthouse.agents.execution.harnesses import registry
        h = registry.harness(machine.harness, self.home)
        if h is None or not hasattr(h, "machine_shell"):
            raise web.HTTPNotFound(text=f"{machine.harness or 'its harness'} has no shell translation")
        try:
            asked = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="not JSON") from None
        if not isinstance(asked, dict) or not isinstance(asked.get("command"), str):
            raise web.HTTPBadRequest(text="{command, cwd}, please")
        answer = web.StreamResponse(headers={"Content-Type": "application/x-ndjson"})
        await answer.prepare(request)
        gone = lambda: request.transport is None or request.transport.is_closing()     # noqa: E731
        executor = Executor.of(machine)
        try:
            async for said in h.machine_shell(executor, machine).run(asked["command"], asked.get("cwd"), gone):
                await answer.write((json.dumps(said) + "\n").encode())
        except ExecutorError as exc:
            await answer.write((json.dumps({"error": str(exc), "code": 1}) + "\n").encode())
        except ConnectionResetError:
            pass
        finally:
            await executor.close()
        try:
            await answer.write_eof()
        except ConnectionResetError:
            pass
        return answer

    async def close(self) -> None:
        for _, _, executor in self._mcp.values():
            await executor.close()
        self._mcp.clear()


def add_routes(app: web.Application, home: Optional[str] = None) -> Optional[Machines]:
    """The /x/<agent>/ routes added to the relay's `app` (before its catch-all), for the home `home` (else its
    LIGHTHOUSE_HOME); none where it has no home."""
    home = home or os.environ.get("LIGHTHOUSE_HOME")
    if not home:
        return None
    machines = Machines(home)
    app.router.add_route("*", "/x/{agent}/mcp", machines.mcp)
    app.router.add_route("GET", "/x/{agent}/exec", machines.exec)
    app.router.add_route("POST", "/x/{agent}/shell", machines.shell)

    async def closing(_app):
        await machines.close()
    app.on_cleanup.append(closing)
    return machines
