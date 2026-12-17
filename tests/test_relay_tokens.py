"""The relay keeps no run token (DESIGN.md, "Step 32", 32.3b1): an agent's registration (run/executors/<agent>.json)
is written without one; each call of the relay's /x/<agent>/ routes carries its run's -- Claude Code's stand-ins and
its ! shell as a bearer header, Codex's exec-server url in its query -- and the relay passes that on to the executor and
into its commands' environment; a run launched before 32.3b1 (its harness sends none there) is served with the token
its registration was written with; none, and the platform answers as its rule says.

    RegistrationTest   the file holds no token, the rest of its environment kept
    RelayTest          which token a call is served with (header, query, the registration's, none); a translation
                       kept per token, made anew for a run started again
    HarnessTest        what each harness is launched to send: Claude Code's stand-ins' header (the variable, never the
                       token), its ! shell's header, Codex's url (the token said nowhere in its notes)
    AccessLogTest      (32.3c0) the relay's access log: a line for each request of its /x/ routes, any run token in its
                       url hidden; none for a model call (it says itself); as aiohttp serves it

Every test runs on a home of its own, never the user's."""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from typing import Any, Dict, List
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from aiohttp.test_utils import make_mocked_request  # noqa: E402

from lighthouse.agents.execution.harnesses import executor  # noqa: E402
from lighthouse.agents.execution.harnesses.executor import Machine  # noqa: E402
from lighthouse.agents.execution.harnesses.launching import Run  # noqa: E402
from lighthouse.agents.execution.model_calls import machines  # noqa: E402
from lighthouse.agents.model.agent import RUN_TOKEN_VAR  # noqa: E402
from lighthouse.utils import run_token  # noqa: E402

URL = "http://127.0.0.1:9/mcp/a1"
TOKEN, OTHER = "t" * 43, "o" * 43


def machine(**env: str) -> Machine:
    return Machine(agent="a1", url=URL, prefix="executor_", cwd="/w", harness="claude", env=dict(env))


class RegistrationTest(unittest.TestCase):
    def test_the_file_holds_no_token_the_rest_kept(self):
        with tempfile.TemporaryDirectory() as home:
            path = executor.register(home, machine(**{RUN_TOKEN_VAR: TOKEN, "LIGHTHOUSE_AGENT": "a1"}))
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            self.assertNotIn(TOKEN, text)
            got = executor.registered(home, "a1")
            assert got is not None
            self.assertEqual(got.env, {"LIGHTHOUSE_AGENT": "a1"})
            self.assertEqual((got.url, got.prefix, got.cwd), (URL, "executor_", "/w"))


class RelayTest(unittest.TestCase):
    def request(self, headers: Dict[str, str] = {}, query: str = "", kind: str = "mcp"):  # noqa: B006
        return make_mocked_request("POST", f"/x/a1/{kind}{query}", headers=headers, match_info={"agent": "a1"})

    def test_the_token_a_call_carries_else_its_registration_s_else_none(self):
        bearer = {run_token.HEADER: run_token.bearer(TOKEN)}
        self.assertEqual(machines.presented(self.request(bearer)), TOKEN)
        self.assertEqual(machines.presented(self.request(query=f"?{run_token.QUERY}={TOKEN}", kind="exec")), TOKEN)
        self.assertIsNone(machines.presented(self.request()))
        served = machines.carrying(machine(), TOKEN)
        self.assertEqual(served.env[RUN_TOKEN_VAR], TOKEN)
        self.assertEqual(machines.Executor.of(served).token, TOKEN)
        before = machine(**{RUN_TOKEN_VAR: OTHER})          # (a registration of a run launched before 32.3b1)
        self.assertEqual(machines.Executor.of(machines.carrying(before, None)).token, OTHER, "its stored token")
        self.assertEqual(machines.Executor.of(machines.carrying(before, TOKEN)).token, TOKEN, "the one carried first")
        self.assertIsNone(machines.Executor.of(machines.carrying(machine(), None)).token, "none: the platform's rule")

    def test_a_translation_is_kept_per_token_and_made_anew_for_a_run_started_again(self):
        with tempfile.TemporaryDirectory() as home:
            executor.register(home, machine())
            routes = machines.Machines(home)
            import asyncio

            async def served(token: str):
                return await routes.stand_ins(self.request({run_token.HEADER: run_token.bearer(token)}))

            async def run():
                one, same, again = await served(TOKEN), await served(TOKEN), await served(OTHER)
                await routes.close()
                return one, same, again
            one, same, again = asyncio.run(run())
        self.assertIs(one, same)
        self.assertIsNot(one, again)
        self.assertEqual(one.env[RUN_TOKEN_VAR], TOKEN, "its commands' environment has the token its calls carry")
        self.assertEqual(again.env[RUN_TOKEN_VAR], OTHER)


class _Recorder(http.server.BaseHTTPRequestHandler):
    seen: List[Dict[str, Any]] = []

    def do_POST(self):
        self.seen.append({"path": self.path, "headers": dict(self.headers)})
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps({"code": 0, "cwd": "/w"}).encode() + b"\n"
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - (its base's name)
        pass


class HarnessTest(unittest.TestCase):
    def run_of(self, token: bool) -> Run:
        env = {"PATH": os.environ.get("PATH", "/bin"), **({RUN_TOKEN_VAR: TOKEN} if token else {})}
        return Run([], ["claude"], env, "g", "/w", machine=machine())

    def test_claude_code_s_stand_ins_send_the_variable_never_the_token(self):
        from lighthouse.agents.execution.harnesses.claude import machine as claude
        h = claude.ClaudeMachine()
        with mock.patch.object(claude, "installed_version", return_value=None):
            args, _, notes = h.machine_launch(self.run_of(True), "http://127.0.0.1:7")
            config = json.loads(args[args.index("--mcp-config") + 1])
            server = next(iter(config["mcpServers"].values()))
            self.assertEqual(server["headers"], {"Authorization": "Bearer ${LIGHTHOUSE_RUN_TOKEN}"})
            self.assertNotIn(TOKEN, json.dumps(args) + json.dumps(notes))
            args, _, _ = h.machine_launch(self.run_of(False), "http://127.0.0.1:7")
            config = json.loads(args[args.index("--mcp-config") + 1])
            self.assertNotIn("headers", next(iter(config["mcpServers"].values())), "a run given none sends none")

    def test_claude_code_s_bang_shell_sends_its_token(self):
        handler = type("Recorder", (_Recorder,), {"seen": []})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/x/a1/shell"
        env = {k: v for k, v in os.environ.items() if k != RUN_TOKEN_VAR}
        bang = os.path.join(ROOT, "lighthouse", "agents", "execution", "harnesses", "claude", "bang.py")
        for token in (TOKEN, None):
            run_env = {**env, "LIGHTHOUSE_BANG_URL": url, **({RUN_TOKEN_VAR: token} if token else {})}
            subprocess.run([sys.executable, bang, "true"], env=run_env, capture_output=True, timeout=60)
        self.assertEqual(handler.seen[0]["headers"].get("Authorization"), f"Bearer {TOKEN}")
        self.assertNotIn("Authorization", handler.seen[1]["headers"])

    def test_codex_s_exec_url_carries_it_in_its_query_said_nowhere(self):
        from lighthouse.agents.execution.harnesses.codex import machine as codex
        h = codex.CodexMachine()
        with mock.patch.object(codex, "codex_version", return_value="0.169.1"):
            _, env, notes = h.machine_launch(self.run_of(True), "http://127.0.0.1:7")
            self.assertTrue(env["CODEX_EXEC_SERVER_URL"].endswith(f"/x/a1/exec?{run_token.QUERY}={TOKEN}"),
                            env["CODEX_EXEC_SERVER_URL"])
            self.assertNotIn(TOKEN, " ".join(notes))
            self.assertIn(run_token.HIDDEN, " ".join(notes))
            _, env, _ = h.machine_launch(self.run_of(False), "http://127.0.0.1:7")
            self.assertNotIn(run_token.QUERY, env["CODEX_EXEC_SERVER_URL"])



class AccessLogTest(unittest.TestCase):
    def said(self, path: str, status: int = 200) -> str:
        import contextlib
        import io
        from aiohttp import web
        from lighthouse.agents.execution.model_calls import relay
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            relay.Said(mock.Mock(), "").log(make_mocked_request("GET", path), web.Response(status=status), 0.012)
        return out.getvalue()

    def test_an_x_route_s_request_is_said_its_token_hidden(self):
        line = self.said(f"/x/a1/exec?{run_token.QUERY}={TOKEN}", 101)
        self.assertEqual(line, f"GET /x/a1/exec?{run_token.QUERY}={run_token.HIDDEN} 101 (12 ms)\n")
        self.assertNotIn(TOKEN, line)
        self.assertEqual(self.said("/h/g/v1/messages"), "", "a model call says itself (#NNNN)")

    def test_as_aiohttp_serves_it(self):
        import asyncio
        import contextlib
        import io
        import urllib.request
        from aiohttp import web
        from lighthouse.agents.execution.model_calls import relay

        async def ok(request):
            return web.Response(text="ok")

        async def run() -> None:
            app = web.Application()
            app.router.add_get("/x/{agent}/mcp", ok)
            runner = web.AppRunner(app, access_log_class=relay.Said)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = runner.addresses[0][1]
            url = f"http://127.0.0.1:{port}/x/a1/mcp?{run_token.QUERY}={TOKEN}"
            await asyncio.get_running_loop().run_in_executor(None, lambda: urllib.request.urlopen(url).read())
            await runner.cleanup()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            asyncio.run(run())
        self.assertIn(f"GET /x/a1/mcp?{run_token.QUERY}={run_token.HIDDEN} 200", out.getvalue())
        self.assertNotIn(TOKEN, out.getvalue())


if __name__ == "__main__":
    unittest.main()
