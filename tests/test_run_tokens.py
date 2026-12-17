"""A token per agent run (DESIGN.md, "Step 32", 32.2b): minted at launch, kept only as its hash in agents.db
(execution/runtime/run_tokens.py), and checked by the agent service -- an `agent:<id>` hello (service/callers.py) and
AgentAPI's `run_of`, which the platform asks for its routes (lighthouse/platform/test/run_tokens.test.ts tests those):

    RuleTest        the rule: the right token answered, another run's or none refused for an agent whose run was
                    given one, a run given none (from before the update) answered as said; an id a codex thread has;
                    only the hash kept; a discarded agent's token no one's
    HelloTest       the agent service's hello and `run_of`, served as it serves them; the token outliving its restart,
                    read by a process of its own
    LaunchTest      what a run is launched with: its environment, its MCP servers' bearer header from that environment
                    (Claude Code's and Codex's: contract 6), the url's query for a harness written to contract 5, its
                    executor's commands, an inherited token never passed on
    CarriedTest     every caller carries it: the relay's executor calls, the edit guard, `lighthouse actors`' hello
    RedactionTest   a logged url or line carrying a token comes out with it out of sight: run_token.py's `redacted`, a
                    run's command line in its log (launch.py's `unsaid`), the relay's request lines

Every test runs on a home of its own (core's home.py `point_at`, as the sessions tests do), never the user's."""

import asyncio
import contextlib
import http.server
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents import db  # noqa: E402
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses.executor import Machine  # noqa: E402
from lighthouse.agents.execution.runtime import agents, launch, run_tokens  # noqa: E402
from lighthouse.agents.model.agent import RUN_TOKEN_VAR, Agent  # noqa: E402
from lighthouse.agents.model.errors import Refused  # noqa: E402
from lighthouse.agents.model.ports import Contributions, Executor as ExecutorPlace, ToolServer  # noqa: E402
from lighthouse.agents.protocols import agent_api  # noqa: E402
from lighthouse.agents.service import callers  # noqa: E402
from lighthouse.agents.service import process as agent_daemon  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.utils import rpc, run_token  # noqa: E402

URL = "http://127.0.0.1:9/mcp/a1"


def made(agent: str, harness: str, cwd: str, **more: str) -> Agent:
    """An agent of the group g, as AgentAPI's `session` would give it."""
    return Agent.from_session({"session_id": agent, "gatherer": "g", "harness": harness, "cwd": cwd,
                               "permission_mode": "auto", "created_at": "2026-12-06T00:00:00+00:00", **more})


class HomeBase(unittest.TestCase):
    """A home of the test's own, with three agents: a1 and cx (codex, started under tmp-x, its thread thread-x) whose
    runs were given tokens, and `old`, run from before the update (none)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gx-run-tokens-")
        self.saved = platform_home.point_at(self.tmp.name)
        self.addCleanup(self._back)
        agents.add(made("a1", "claude", self.tmp.name))
        agents.add(made("cx", "codex", self.tmp.name, started_as="tmp-x", harness_id="thread-x"))
        agents.add(made("old", "claude", self.tmp.name))
        self.a1, self.cx = run_tokens.mint("a1"), run_tokens.mint("cx")

    def _back(self):
        platform_home.point_at(self.saved)
        self.tmp.cleanup()


class RuleTest(HomeBase):
    def test_the_right_token_is_answered_and_another_runs_or_none_is_refused(self):
        self.assertEqual(run_tokens.check("a1", self.a1), "a1")
        with self.assertRaisesRegex(Refused, "refused as a1"):
            run_tokens.check("a1", self.cx)
        with self.assertRaisesRegex(Refused, "no agent's current run"):
            run_tokens.check("a1", "made-up")
        with self.assertRaisesRegex(Refused, "a1's commands carry a1's own run token"):
            run_tokens.check("a1", None)
        with self.assertRaisesRegex(Refused, "this command has none"):
            run_tokens.check("a", None)                   # an id's start naming it (`lighthouse actors --as a`)

    def test_a_refusal_says_why_in_plain_words_and_what_to_do_instead(self):
        with self.assertRaises(Refused) as none:              # (`lighthouse actors --as a1` in the user's own shell)
            run_tokens.check("a1", None)
        said = str(none.exception)
        for words in ("a1's commands carry a1's own run token", "LIGHTHOUSE_RUN_TOKEN", "this command has none",
                      "refused as a1", "your own shell, or another agent's", "run the command in a1's own shell",
                      "or ask a1 to run it"):
            self.assertIn(words, said)
        with self.assertRaises(Refused) as anothers:          # (run in cx's shell, as a1)
            run_tokens.check("a1", self.cx)
        self.assertIn("this command runs in cx's shell, and its run token is cx's, so it is refused as a1",
                      str(anothers.exception))
        self.assertIn("`lighthouse agents send a1 ...`", str(anothers.exception))
        with self.assertRaises(Refused) as stale:             # (a run that has ended)
            run_tokens.check("a1", "made-up")
        self.assertIn("belongs to no agent's current run", str(stale.exception))
        self.assertIn("Run the command again in the agent's shell", str(stale.exception))

    def test_a_run_given_none_keeps_the_rule_of_before(self):
        self.assertIsNone(run_tokens.check("old", None))
        self.assertIsNone(run_tokens.check("never-run-here", None))      # (an agent not launched by this service)
        with self.assertRaisesRegex(Refused, "refused as old"):
            run_tokens.check("old", self.a1)                             # a token says whose run it is: not old's

    def test_every_id_an_agent_has_is_its_own_with_its_token(self):
        for said in ("cx", "tmp-x", "thread-x"):
            with self.subTest(said):
                self.assertEqual(run_tokens.check(said, self.cx), "cx")
                with self.assertRaises(Refused):
                    run_tokens.check(said, None)

    def test_a_codex_thread_its_row_does_not_name_yet_is_its_own_as_its_log_names_it(self):
        agents.add(made("cy", "codex", self.tmp.name))
        cy = run_tokens.mint("cy")
        with mock.patch("lighthouse.agents.execution.runtime.sessions.own_id",
                        side_effect=lambda a: "thread-y" if a.id == "cy" else a.id):
            self.assertEqual(run_tokens.check("thread-y", cy), "cy")
            with self.assertRaisesRegex(Refused, "this command has none"):
                run_tokens.check("thread-y", None)

    def test_a_new_run_s_token_replaces_its_last(self):
        again = run_tokens.mint("a1")
        self.assertEqual(run_tokens.check("a1", again), "a1")
        with self.assertRaisesRegex(Refused, "no agent's current run"):
            run_tokens.check("a1", self.a1)

    def test_only_the_hash_is_kept(self):
        with open(db.path(), "rb") as fh:
            kept = fh.read()
        self.assertNotIn(self.a1.encode(), kept)
        self.assertIn(run_token.hashed(self.a1).encode(), kept)
        with contextlib.closing(sqlite3.connect(db.path())) as conn, conn:
            self.assertEqual(conn.execute("SELECT hash FROM run_tokens WHERE agent = 'a1'").fetchone()[0],
                             run_token.hashed(self.a1))

    def test_a_discarded_agent_s_token_is_no_one_s(self):
        from lighthouse.agents.execution.harnesses import executor
        executor.register(self.tmp.name, Machine(agent="a1", url=URL, prefix="executor_", cwd=self.tmp.name,
                                                 env={RUN_TOKEN_VAR: self.a1}))
        with db.transaction("sessions") as conn:
            agents.discard(conn, agents.get("a1"))
        self.assertIsNone(run_tokens.agent_of(self.a1))
        self.assertEqual(run_tokens.agent_of(self.cx), "cx")
        self.assertIsNone(executor.registered(self.tmp.name, "a1"), "its raw token's one copy on disk, gone too")

    def test_an_ended_run_s_token_is_refused_and_the_agent_still_needs_one(self):
        """(exec identity) Its run over (`end`): a command it left running, its token in its environment, acts as it no
        more -- refused as an ended run's; a call with no token refused as before; its next run given a good one."""
        self.assertTrue(run_tokens.end("a1"))
        self.assertFalse(run_tokens.end("a1"))                               # (once)
        with self.assertRaisesRegex(Refused, "no agent's current run"):
            run_tokens.check("a1", self.a1)
        self.assertIn("a1", run_tokens.tokened(["a1"]))
        with self.assertRaisesRegex(Refused, "this command has none"):
            run_tokens.check("a1", None)
        again = run_tokens.mint("a1")
        self.assertEqual(run_tokens.check("a1", again), "a1")
        self.assertEqual(run_tokens.check("cx", self.cx), "cx")              # (another agent's untouched)

    def test_run_of_answers_the_platform_by_the_same_rule(self):
        self.assertEqual(callers.run_of("a1", self.a1), agent_api.RunOf(agent="a1", proven=True))
        self.assertEqual(callers.run_of("old", None), agent_api.RunOf(agent="old", proven=False))
        with self.assertRaises(Refused):
            callers.run_of("a1", None)
        with self.assertRaises(Refused):
            callers.run_of("a1", self.cx)


class _Actors:
    """The agent side, as much of it as these calls ask: whom an agent's `lighthouse actors` call is answered as, and
    `run_of`."""

    def __init__(self):
        self.parts = type("Parts", (), {"hub": type("Hub", (), {"version": 0})()})()

    def _version(self):
        return 7

    def actors_list(self, *, all=False, actor=None):
        return {"gatherer": "g", "you": callers.asker(actor), "node": None, "actors": [], "over": [], "closed": 0}

    def run_of(self, actor, token=None):
        return callers.run_of(actor, token)


class HelloTest(HomeBase):
    """The agent service's hello and `run_of`, served as it serves them (process.py's `_server`)."""

    def setUp(self):
        super().setUp()
        self.links: List[Any] = []
        self.serve()

    def serve(self):
        said = mock.patch.object(agent_daemon, "say", lambda _text: None)
        said.start()
        self.addCleanup(said.stop)
        self.daemon = agent_daemon.Daemon(self.tmp.name)
        self.daemon.local = _Actors()
        self.path = os.path.join(self.tmp.name, "a.sock")
        self.server = self.daemon._server(self.path)
        self.addCleanup(self._stop)

    def _stop(self):
        for link in self.links:
            link.close()
        self.server.stop(0.5)

    def as_agent(self, said: str, token: Optional[str]) -> agent_api.Client:
        link = rpc.Client(self.path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller=f"agent:{said}",
                          hello={"token": token} if token else None, timeout=10.0, reconnect=False, name="test-agent")
        self.links.append(link)
        return agent_api.Client(link)

    def test_an_agent_s_hello_is_refused_since_11_0_told_to_update(self):
        """(37.3c) AgentAPI 11.0 answers the platform alone: an agent's hello (a `lighthouse actors` of before 11.0, a
        client machine's over its link) refused, with or without its run's token, told to update its Lighthouse."""
        for said, token in (("a1", self.a1), ("old", None)):
            with self.subTest(said=said), self.assertRaisesRegex(rpc.Refused, "update Lighthouse where this command runs"):
                self.as_agent(said, token).actors_list()

    def test_lighthouse_actors_as_an_agent_from_the_user_s_shell_says_why(self):
        """`lighthouse actors --as a1` in a shell with no run token: the platform's routes refuse it by `run_of`, in its
        words -- why, and what to do instead."""
        with self.assertRaises(Refused) as refused:
            callers.run_of("a1", None)
        said = str(refused.exception)
        self.assertTrue(said.startswith("a1's commands carry a1's own run token"), said)
        self.assertIn("run the command in a1's own shell", said)

    def test_the_platform_asks_run_of(self):
        link = rpc.Client(self.path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller="platform",
                          timeout=10.0, reconnect=False, name="test-platform")
        self.links.append(link)
        self.assertEqual(link.call("run_of", {"actor": "a1", "token": self.a1}), {"agent": "a1", "proven": True})
        self.assertEqual(link.call("run_of", {"actor": "old"}), {"agent": "old", "proven": False})
        with self.assertRaisesRegex(rpc.Error, "this command has none"):
            link.call("run_of", {"actor": "a1"})

    def test_the_token_outlives_the_agent_service_s_restart(self):
        self._stop()
        self.links = []
        db._made.clear()                                  # (nothing this process knew of the database kept)
        self.serve()                                      # the service again, on the same home
        link = rpc.Client(self.path, interface=agent_api.INTERFACE, version=agent_api.VERSION, caller="platform",
                          timeout=10.0, reconnect=False, name="test-platform")
        self.links.append(link)
        self.assertEqual(link.call("run_of", {"actor": "a1", "token": self.a1}), {"agent": "a1", "proven": True})
        with self.assertRaisesRegex(rpc.Error, "this command has none"):
            link.call("run_of", {"actor": "a1"})
        read = ("import sys; from lighthouse.agents.execution.runtime import run_tokens; "
                "print(run_tokens.agent_of(sys.argv[1]))")       # a process of its own reads it
        env = {**os.environ, "LIGHTHOUSE_HOME": self.tmp.name, "PYTHONPATH": ROOT}
        env.pop(RUN_TOKEN_VAR, None)
        got = subprocess.run([sys.executable, "-c", read, self.a1], env=env, capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(got.stdout.strip(), "a1", got.stderr)


class _Contract5:
    """A harness's launcher written to contract 5: its `mcp_args` takes no `token_env`."""

    def mcp_args(self, name: str, url: str) -> List[str]:
        return ["--mcp", f"{name}={url}"]


class LaunchTest(HomeBase):
    def agent(self, harness: str = "claude") -> Agent:
        return made("a1", harness, self.tmp.name)

    def test_its_environment_carries_its_token_and_never_an_inherited_one(self):
        env = launch.actor_env(self.agent(), launch.agent_env({"PATH": "/bin", RUN_TOKEN_VAR: "the-platform-s"}),
                               self.a1)
        self.assertEqual(env[RUN_TOKEN_VAR], self.a1)
        self.assertNotIn(RUN_TOKEN_VAR, launch.agent_env({"PATH": "/bin", RUN_TOKEN_VAR: "the-platform-s"}))
        self.assertNotIn(RUN_TOKEN_VAR, launch.actor_env(self.agent(), {"PATH": "/bin"}))   # (no token: none)

    def test_claude_code_and_codex_send_it_as_a_bearer_header_read_from_their_environment(self):
        given = Contributions(tools=[ToolServer("tools", URL, instead="")])
        claude = launch.contributed_args(given, self.agent("claude"), own=False, token=self.a1)
        config = json.loads(claude[claude.index("--mcp-config") + 1])["mcpServers"]["tools"]
        self.assertEqual(config["headers"], {"Authorization": "Bearer ${LIGHTHOUSE_RUN_TOKEN}"})
        self.assertEqual(config["url"], URL)
        codex = launch.contributed_args(given, self.agent("codex"), own=False, token=self.a1)
        self.assertIn('mcp_servers.tools.bearer_token_env_var="LIGHTHOUSE_RUN_TOKEN"', codex)
        for args in (claude, codex):
            self.assertFalse(any(self.a1 in a for a in args), "the token is on no command line")
        self.assertEqual(launch.contributed_args(given, self.agent("claude"), own=False),
                         [*harnesses.get("claude").mcp_args("tools", URL),
                          *harnesses.get("claude").unasked_args("tools", launch.UNASKED)])

    def test_a_harness_written_to_contract_5_gets_it_in_the_url_s_query_out_of_its_log(self):
        old = _Contract5()
        args = launch.mcp_args(old, "tools", URL, self.a1)          # type: ignore[arg-type]
        self.assertEqual(args, ["--mcp", f"tools={URL}?run_token={self.a1}"])
        logged = " ".join(launch.unsaid(args, None))
        self.assertNotIn(self.a1, logged)
        self.assertIn("run_token=<run token>", logged)

    def test_its_executor_s_commands_carry_it_too(self):
        given = Contributions(tools=[ToolServer("ag-apps", URL, instead="")],
                              executor=ExecutorPlace(server="ag-apps", prefix="executor_"))
        machine = launch.machine_of(given, self.agent(), self.a1)
        self.assertIsNotNone(machine)
        self.assertEqual(machine.env[RUN_TOKEN_VAR], self.a1)
        self.assertNotIn(RUN_TOKEN_VAR, launch.machine_of(given, self.agent()).env)

    def test_a_run_launched_with_no_executor_takes_back_the_last_one_s_word_and_token(self):
        from lighthouse.agents.execution.harnesses import executor, launching
        executor.register(self.tmp.name, Machine(agent="a1", url=URL, prefix="executor_", cwd=self.tmp.name,
                                                 env={RUN_TOKEN_VAR: self.a1}))
        with mock.patch.object(launching, "launch", return_value=launching.Launch(argv=["x"], env={})):
            launch.launched(self.agent(), ["x"], {}, os.getpid(), None)
        self.assertIsNone(executor.registered(self.tmp.name, "a1"))

    def test_the_runner_mints_one_a_run_kept_for_the_turns_of_a_process_a_turn(self):
        from lighthouse.agents.execution.runtime.runner import Runner
        r = Runner(registry=None, session_id="a1")
        first = r._token(fresh=True)
        self.assertEqual(r._token(fresh=False), first)            # `codex exec`'s next turn: the same run's
        second = r._token(fresh=True)                             # a new terminal, a new headless process: a new one
        self.assertNotEqual(second, first)
        self.assertEqual(run_tokens.agent_of(second), "a1")
        self.assertIsNone(run_tokens.agent_of(first))
        with r.lock:
            r._retire()                                           # its run over (closed, its terminal gone)
        self.assertIsNone(run_tokens.agent_of(second))
        third = r._token(fresh=False)                             # its next run: a new one, never the retired
        self.assertNotEqual(third, second)
        self.assertEqual(run_tokens.agent_of(third), "a1")


class _Recorder(http.server.BaseHTTPRequestHandler):
    """Records each POST's headers and body, and answers `answer`."""
    seen: List[Dict[str, Any]] = []
    answer: Dict[str, Any] = {}
    status = 200

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        type(self).seen.append({"headers": dict(self.headers), "body": self.rfile.read(length), "path": self.path})
        out = json.dumps(type(self).answer).encode()
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_args):
        pass


class CarriedTest(HomeBase):
    def recorder(self, answer: Dict[str, Any], status: int = 200) -> str:
        handler = type("Recorder", (_Recorder,), {"seen": [], "answer": answer, "status": status})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.seen = handler.seen
        return f"http://127.0.0.1:{server.server_address[1]}"

    def test_the_relay_s_executor_calls_carry_it(self):
        from lighthouse.agents.execution.model_calls.machines import Executor
        url = self.recorder({"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "{}"}]}})
        machine = Machine(agent="a1", url=f"{url}/mcp/a1", prefix="executor_", cwd=self.tmp.name,
                          env={RUN_TOKEN_VAR: self.a1})

        async def called():
            executor = Executor.of(machine)
            try:
                await executor.call("stat", {"path": "/"})
            finally:
                await executor.close()
        asyncio.run(called())
        self.assertEqual(self.seen[0]["headers"].get("Authorization"), f"Bearer {self.a1}")

    def test_the_edit_guard_carries_it_from_its_harness_s_environment(self):
        from lighthouse.agents.execution.runtime import edit_guard
        url = self.recorder({"deny": "an app has it open"})
        command = edit_guard.command(f"{url}/api/apps/guard?gatherer=g&channel=a1", "claude")
        self.assertNotIn(self.a1, command)
        env = {**os.environ, RUN_TOKEN_VAR: self.a1}
        env.pop("PYTHONPATH", None)
        got = subprocess.run(command, shell=True, input=json.dumps({"tool_input": {"file_path": "/w/a.tex"}}),
                             env=env, capture_output=True, text=True, timeout=60)
        self.assertIn("an app has it open", got.stdout, got.stderr)
        self.assertEqual(self.seen[0]["headers"].get("Authorization"), f"Bearer {self.a1}")

    def test_lighthouse_actors_says_it_in_its_platform_ops(self):
        """(37.3c: every op the platform's, none a hello of the agent service's) its run's token, a bearer header."""
        from lighthouse.cli import actors
        url = self.recorder({"ok": True})
        with mock.patch.dict(os.environ, {RUN_TOKEN_VAR: self.a1}):
            actors.ask(url, "agent", {"actor": "a1"}, api="apps")
        self.assertEqual(self.seen[0]["headers"].get("Authorization"), f"Bearer {self.a1}")

    def test_lighthouse_apps_as_an_agent_from_the_user_s_shell_says_why(self):
        """`lighthouse apps --as a1` with no run token: the platform's 403 says the agent service's words, printed as
        they are."""
        from lighthouse.cli import apps
        why = run_tokens.NONE.format(said="a1", var=RUN_TOKEN_VAR)
        url = self.recorder({"error": why}, status=403)
        err = io.StringIO()
        env = {k: v for k, v in os.environ.items() if k != RUN_TOKEN_VAR}
        with mock.patch.dict(os.environ, {**env, "LIGHTHOUSE_PLATFORM": url}, clear=True), \
                contextlib.redirect_stderr(err):
            self.assertEqual(apps.main(["--as", "a1", "list"]), 1)
        self.assertEqual(err.getvalue().strip(), f"lighthouse apps: {why}")
        self.assertNotIn("Authorization", self.seen[0]["headers"])

    def test_agapps_sends_it(self):
        sys.path.insert(0, os.path.join(ROOT, "lighthouse", "cli", "pylib"))
        self.addCleanup(sys.path.remove, os.path.join(ROOT, "lighthouse", "cli", "pylib"))
        import agapps
        url = self.recorder({"content": [{"type": "text", "text": "hi"}], "isError": False})
        with mock.patch.dict(os.environ, {RUN_TOKEN_VAR: self.a1, "LIGHTHOUSE_PLATFORM": url, "LIGHTHOUSE_AGENT": "a1"}):
            agapps.call("book_read", {})
        self.assertEqual(self.seen[0]["headers"].get("Authorization"), f"Bearer {self.a1}")


class RedactionTest(unittest.TestCase):
    TOKEN = "S3cr3t-T0ken_value"

    def test_a_logged_url_carrying_a_token_comes_out_redacted(self):
        for text in (run_token.with_token("http://127.0.0.1:4200/mcp/a1?x=1", self.TOKEN),
                     f"POST /mcp/a1?run_token={self.TOKEN} HTTP/1.1",
                     f"Authorization: Bearer {self.TOKEN}",
                     f"env {RUN_TOKEN_VAR}={self.TOKEN} lighthouse actors"):
            with self.subTest(text):
                shown = run_token.redacted(text)
                self.assertNotIn(self.TOKEN, shown)
                self.assertIn(run_token.HIDDEN, shown)
        reference = '{"Authorization": "Bearer ${LIGHTHOUSE_RUN_TOKEN}"}'      # (a variable named: no secret, kept)
        self.assertEqual(run_token.redacted(reference), reference)

    def test_the_relay_s_request_lines_name_no_token(self):
        from aiohttp.test_utils import TestClient, TestServer
        from lighthouse.agents.execution.model_calls.relay import make_app

        async def run() -> str:
            out = io.StringIO()
            app = make_app("http://127.0.0.1:9", lambda request: None)     # (nothing upstream: no answer from it)
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    await client.post(f"/v1/messages?run_token={self.TOKEN}", json={"model": "m"})
            finally:
                await client.close()
            return out.getvalue()
        logged = asyncio.run(run())
        self.assertIn("/v1/messages?run_token=<run token>", logged)
        self.assertNotIn(self.TOKEN, logged)


if __name__ == "__main__":
    unittest.main()
