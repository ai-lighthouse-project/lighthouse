"""What the application gives each agent at launch, as the agent layer asks for it (galaxia/agents/model/ports.py):
a fake provider driving the runtime's sessions as the platform's tool gateway does (tool_gateway.py's PROVIDER) --
what the agent is started with, made its harness's own options (sessions.py's `contributed_args`), and which tool
servers a terminal's first message waits for (`taken_tools`; test_platform_sessions.py's ChatToolsTest)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from galaxia.agents.execution import harnesses  # noqa: E402
from galaxia.agents.protocols.agent_api import Contributions, Hook, ToolServer  # noqa: E402
from galaxia.agents.service import handlers as agent_side  # noqa: E402
from galaxia.agents.model.ports import EDIT, NO_CONTRIBUTIONS  # noqa: E402
from galaxia.agents.execution.runtime import launch, sessions  # noqa: E402
from galaxia.agents.protocols.declared import AGENT_CALLS  # noqa: E402
from galaxia.core import home as platform_home  # noqa: E402
from galaxia.agents.model.agent import Agent  # noqa: E402
from test_platform_sessions import FakeContributions, SessionsBase  # noqa: E402

URL = "http://127.0.0.1:9/mcp/c1"
GUARD = "python guard.py http://127.0.0.1:9/guard claude"
GIVEN = Contributions(tools=[ToolServer("tools", URL, instead="Run `tools call` in your shell.")],
                      hooks=[Hook(EDIT, "http://127.0.0.1:9/guard", command=GUARD),
                             Hook("pre_tool_use", "http://127.0.0.1:9/other")],
                      instructions="Use the tools.")


class ArgsTest(unittest.TestCase):
    """What a session is started with for what it is given: each harness's own options for it, as harness_kit says."""

    def test_a_harness_that_takes_an_mcp_server_gets_it_the_instructions_and_the_guard(self):
        claude = harnesses.get("claude")
        s = {"session_id": "c1", "gatherer": "g", "harness": "claude"}
        self.assertEqual(sessions.contributed_args(GIVEN, Agent.from_session(s)),
                         [*claude.mcp_args("tools", URL),
                          *claude.unasked_args("tools", launch.UNASKED),
                          *claude.instruction_args("Use the tools."), *claude.edit_guard_args(GUARD)])
        self.assertEqual(sessions.taken_tools(GIVEN, Agent.from_session(s)), GIVEN.tools)

    def test_a_call_of_one_of_its_tools_may_last_as_long_as_the_platform_holds_a_wait(self):
        """The platform's gateway holds one call of actors_wait up to its WAIT_MOST (galaxia/platform/src/agents/
        actor_tools.ts): each harness that takes an MCP server is let wait longer on one of its calls (MCP_TOOL_SECONDS:
        Claude Code's `timeout`, ms, in --mcp-config; Codex's `tool_timeout_sec`), not its own 60 s."""
        import re
        from galaxia.agents.execution.harnesses.base import MCP_TOOL_SECONDS
        claude_args = harnesses.get("claude").mcp_args("tools", URL)
        server = json.loads(claude_args[claude_args.index("--mcp-config") + 1])["mcpServers"]["tools"]
        self.assertEqual(server, {"type": "http", "url": URL, "alwaysLoad": True, "timeout": MCP_TOOL_SECONDS * 1000})
        self.assertEqual(harnesses.get("codex").mcp_args("tools", URL),
                         ["-c", f'mcp_servers.tools.url="{URL}"', "-c", f"mcp_servers.tools.tool_timeout_sec={MCP_TOOL_SECONDS}"])
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "galaxia", "platform", "src", "agents", "actor_tools.ts"), encoding="utf-8") as fh:
            most = int(re.search(r"export const WAIT_MOST = (\d+);", fh.read()).group(1))
        self.assertGreaterEqual(MCP_TOOL_SECONDS - most, 60)          # its answer has time to come back

    def test_the_calls_an_agent_makes_are_called_unasked_in_any_permission_mode(self):
        """Each tool server a harness takes comes with the agent layer's calls an agent makes -- the platform's tools of
        those names (actors_new, actors_wait, ...) -- let through without a permission prompt: Claude Code's allow
        rule (`--allowedTools`, in the `=` form, so that it takes none of what follows it), Codex's approval mode."""
        self.assertIn("actors_new", AGENT_CALLS)
        self.assertIn("actors_wait", AGENT_CALLS)
        self.assertIn("actors_close", AGENT_CALLS)
        self.assertNotIn("sessions", AGENT_CALLS)                     # the platform's alone
        self.assertNotIn("set_role", AGENT_CALLS)
        claude, codex = harnesses.get("claude"), harnesses.get("codex")
        self.assertEqual(claude.unasked_args("ag-apps", ["actors_new", "actors_wait"]),
                         ["--allowedTools=mcp__ag-apps__actors_new,mcp__ag-apps__actors_wait"])
        self.assertEqual(codex.unasked_args("ag-apps", ["actors_new", "actors_wait"]),
                         ["-c", 'mcp_servers.ag-apps.tools.actors_new.approval_mode="approve"',
                          "-c", 'mcp_servers.ag-apps.tools.actors_wait.approval_mode="approve"'])
        self.assertEqual(claude.unasked_args("ag-apps", []), [])
        # (DESIGN.md, "Agent, not actor") a launch lets its harness call the tools by their names now, agents_*, and
        # tells the platform so (launch.NAMES_QUERY on the ag-apps URL), which lists them so; a run launched before was
        # let call actors_* and is listed those (agent_routes.ts) -- either name reaching the same agent call
        self.assertEqual([t for t in launch.UNASKED if t.startswith(("agents_", "actors_"))],
                         ["agents_" + c[len("actors_"):] if c.startswith("actors_") else c
                          for c in (*AGENT_CALLS[:AGENT_CALLS.index("actors_apps") + 1], "actors_when", "actors_watches",
                                    "actors_unwatch", *AGENT_CALLS[AGENT_CALLS.index("actors_apps") + 1:])])
        self.assertEqual(launch.NAMES_QUERY, ("tool_names", "lighthouse"))   # (since the rename: lighthouse_exec, ...)
        for name, h in (("claude", claude), ("codex", codex)):
            with self.subTest(name):
                agent = Agent.from_session({"session_id": "c1", "gatherer": "g", "harness": name})
                got = sessions.contributed_args(GIVEN, agent)
                mcp = h.mcp_args("tools", URL)
                self.assertEqual(got[:len(mcp)], mcp)
                self.assertEqual(got[len(mcp):len(mcp) + len(h.unasked_args("tools", launch.UNASKED))],
                                 h.unasked_args("tools", launch.UNASKED))
        self.assertEqual(harnesses.get("antigravity").unasked_args("tools", launch.UNASKED), [])   # takes no server

    def test_galaxia_exec_is_never_called_unasked_its_harness_s_own_check_reviews_it(self):
        """A program may run any command on the agent's machine: in every permission mode its harness's own check takes
        it as it would a command of its own -- Claude Code's auto-mode classifier or its prompt, Codex's reviewer or its
        approvals, nothing in a bypass (the user's, DESIGN.md "Step 33") -- while the agent's own calls stay unasked."""
        self.assertNotIn("galaxia_exec", launch.UNASKED)
        self.assertIn("auto", sessions.PERMISSION_MODES)
        self.assertIn("manual", sessions.PERMISSION_MODES)            # (Claude Code's default: asks)
        for mode in sessions.PERMISSION_MODES:                        # every mode a session may be made in
            for name in ("claude", "codex"):
                with self.subTest(mode=mode, harness=name):
                    agent = Agent.from_session({"session_id": "c1", "gatherer": "g", "harness": name,
                                                "permission_mode": mode})
                    self.assertEqual(agent.permission_mode, mode)
                    got = " ".join(sessions.contributed_args(GIVEN, agent))
                    self.assertNotIn("galaxia_exec", got)
                    own_unasked = ("mcp__tools__agents_new" if name == "claude"
                                   else 'mcp_servers.tools.tools.agents_new.approval_mode="approve"')
                    self.assertIn(own_unasked, got)
                    self.assertNotIn("actors_", got)        # (DESIGN.md, "Agent, not actor": the names listed now)

    def test_one_that_takes_none_is_told_what_to_do_instead(self):
        agy = harnesses.get("antigravity")
        s = {"session_id": "c3", "gatherer": "g", "harness": "antigravity"}
        self.assertIsNone(agy.mcp_args("tools", URL))
        self.assertEqual(sessions.contributed_args(GIVEN, Agent.from_session(s)),
                         [*agy.instruction_args("Run `tools call` in your shell.\n\nUse the tools."),
                          *agy.edit_guard_args(GUARD)])
        self.assertEqual(sessions.taken_tools(GIVEN, Agent.from_session(s)), [])                  # nothing for a first message to wait on

    def test_an_agent_with_instructions_of_its_own_is_not_given_these_as_its_own(self):
        claude = harnesses.get("claude")
        s = {"session_id": "c1", "gatherer": "g", "harness": "claude", "role": "coordinator"}
        self.assertEqual(sessions.contributed_args(GIVEN, Agent.from_session(s)),
                         [*claude.mcp_args("tools", URL),
                          *claude.unasked_args("tools", launch.UNASKED),
                          *claude.edit_guard_args(GUARD)])
        app_agent = {**s, "role": json.dumps({"app": "notes", "key": "k"})}  # an app's agent: these are its own
        self.assertIn("Use the tools.", " ".join(sessions.contributed_args(GIVEN, Agent.from_session(app_agent))))
        lead = Agent.from_session(s)            # a coordinator agent made so while it ran, told nothing of its role
        self.assertEqual(sessions.contributed_args(GIVEN, lead, own=False),
                         sessions.contributed_args(GIVEN, Agent.from_session({**s, "role": None})))

    def test_an_edit_hook_given_a_url_is_the_agent_layer_s_guard_asking_it(self):
        """The application names where to ask (its url); the agent layer runs its own guard as the harness runs one,
        for that harness (edit_guard.py: the path the harness gives, its words for a refusal)."""
        from galaxia.agents.execution.runtime import edit_guard
        given = Contributions(hooks=[Hook(EDIT, "http://127.0.0.1:9/guard?gatherer=g&channel=c1")])
        for name in ("claude", "antigravity"):
            h = harnesses.get(name)
            s = {"session_id": "c1", "gatherer": "g", "harness": name}
            guard = edit_guard.command("http://127.0.0.1:9/guard?gatherer=g&channel=c1", name)
            self.assertEqual(sessions.contributed_args(given, Agent.from_session(s)), list(h.edit_guard_args(guard)))
        self.assertIn(os.path.join("galaxia", "agents", "execution", "runtime", "edit_guard.py"), guard)
        self.assertEqual(sessions.contributed_args(Contributions(hooks=[Hook(EDIT)]), Agent.from_session(s)), [])   # nothing to ask

    def test_nothing_given_nothing_added(self):
        s = {"session_id": "c1", "gatherer": "g", "harness": "claude"}
        self.assertEqual(sessions.contributed_args(Contributions(), Agent.from_session(s)), [])
        self.assertEqual(sessions.contributed_args(NO_CONTRIBUTIONS.launch(s), Agent.from_session(s)), [])
        self.assertIsNone(NO_CONTRIBUTIONS.listed(s, GIVEN.tools[0]))
        self.assertEqual(sessions.contributed_args(GIVEN, Agent.from_session({**s, "harness": "unknown"})), [])   # no rules for it


class OwnSubagentsTest(unittest.TestCase):
    """`[agents] subagents` (DESIGN.md, "Step 26", 4), read at each launch: "actors" (the default: no setting, or
    another value) leaves each harness's own subagent tools out -- Claude Code's Agent and Workflow, Codex's spawn_agent
    families -- Antigravity keeping its own; "harness" leaves them be."""

    def setUp(self):
        self.tmp = __import__("tempfile").TemporaryDirectory()
        self.saved = platform_home.point_at(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(platform_home.point_at, self.saved)

    def setting(self, text):
        with open(os.path.join(self.tmp.name, "config.toml"), "w") as fh:
            fh.write(text)

    def own(self, harness):
        return launch.own_subagents(Agent.from_session({"session_id": "c1", "gatherer": "g", "harness": harness}))

    def test_each_harness_s_launch_args_for_each_value(self):
        from galaxia.agents.settings import agents as settings_of
        expected = {"claude": ["--disallowedTools=Agent,Workflow"],                # its subagents, its scripts of them
                    "codex": ["-c", "features.multi_agent=false",
                              "-c", "features.multi_agent_v2.disable_native_tools=true"],
                    "antigravity": []}
        self.assertEqual(settings_of.agents(self.tmp.name).subagents, "actors")       # no config.toml: the default
        for name, args in expected.items():
            self.assertEqual(self.own(name), args, name)
        self.assertEqual(self.own("unknown"), [])                                      # no rules for it
        for other in ('subagents = "actors"', 'subagents = "both"', "subagents = 1", 'chat = "headless"'):
            self.setting(f"[agents]\n{other}\n")
            with self.subTest(other):
                self.assertEqual(settings_of.agents(self.tmp.name).subagents, "actors")
                for name, args in expected.items():
                    self.assertEqual(self.own(name), args, name)
        self.setting('[agents]\nsubagents = "harness"\n')
        self.assertEqual(settings_of.agents(self.tmp.name).subagents, "harness")
        for name in expected:
            self.assertEqual(self.own(name), [], name)


class LaunchTest(SessionsBase):
    """Sessions ask their provider as each agent starts, with its row, and start it with what it gives."""

    def argvs(self):
        with open(self.log) as fh:
            return [json.loads(line)["argv"] for line in fh if '"argv"' in line]

    def test_a_headless_agent_is_started_with_what_it_is_given(self):
        given = FakeContributions(GIVEN)
        self.s.close()
        self.s = sessions.Sessions(contributions=given)
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: os.path.exists(self.log) and self.argvs())
        [argv] = self.argvs()
        self.assertEqual(json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["tools"]["url"], URL)
        self.assertIn(GUARD, argv[argv.index("--settings") + 1])
        [row] = [r for r in given.asked if r["session_id"] == sid]
        self.assertEqual((row["gatherer"], row["harness"], row["cwd"]), ("g", "claude", self.work))

    def test_claude_receives_its_app_skill_and_advertises_it_to_the_gateway(self):
        name = "lighthouse-notes"           # (the platform's skills by their names since the rename to Lighthouse)
        skill = "---\nname: lighthouse-notes\ndescription: Read the notebook.\n---\nUse notes_read.\n"
        given = FakeContributions(Contributions(tools=[ToolServer("ag-apps", URL)], skills={name: skill}))
        self.s.close()
        self.s = sessions.Sessions(contributions=given)
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: os.path.exists(self.log) and self.argvs())
        [argv] = self.argvs()
        self.assertNotIn("--add-dir", argv)
        directory = argv[argv.index("--plugin-dir") + 1]
        with open(os.path.join(directory, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"name": "lighthouse"})
        with open(os.path.join(directory, "skills", name, "SKILL.md"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), skill)
        config = json.loads(argv[argv.index("--mcp-config") + 1])
        self.assertEqual(config["mcpServers"]["ag-apps"]["url"], URL + "?app_skills=notes&tool_names=lighthouse")

    def test_its_own_subagent_tool_left_out_as_the_settings_say_at_each_launch(self):
        """The setting read at each launch: a headless Claude Code started with `--disallowedTools=Agent,Workflow` once it says
        "actors", and without it again once it says "harness"."""
        self.s.close()
        self.s = sessions.Sessions(contributions=FakeContributions(GIVEN))
        path = os.path.join(platform_home.HOME, "config.toml")
        with open(path, "w") as fh:
            fh.write('[agents]\nchat = "headless"\nsubagents = "actors"\n')
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: os.path.exists(self.log) and self.argvs())
        [argv] = self.argvs()
        self.assertIn("--disallowedTools=Agent,Workflow", argv)
        self.assertIn("--allowedTools=" + ",".join(f"mcp__tools__{t}" for t in launch.UNASKED), argv)   # (in auto)
        self.s.stop(sid)
        with open(path, "w") as fh:
            fh.write('[agents]\nchat = "headless"\nsubagents = "harness"\n')
        self.s.send(sid, "again")
        self.until(lambda: len(self.argvs()) == 2)
        self.assertFalse(any(a.startswith("--disallowedTools") for a in self.argvs()[1]))

    def test_with_no_provider_nothing_is_added(self):
        self.assertIs(self.s.contributions, NO_CONTRIBUTIONS)
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, "hi")
        self.until(lambda: os.path.exists(self.log) and self.argvs())
        [argv] = self.argvs()
        self.assertNotIn("--mcp-config", argv)
        self.assertNotIn("--settings", argv)

    def test_build_hands_the_provider_to_the_sessions(self):
        given = FakeContributions(GIVEN)
        api = agent_side.build(False, contributions=given)
        self.addCleanup(api.shutdown)
        self.assertIs(api.parts.sessions.contributions.provider, given)   # (ports.py's: the domain's of what it gives)


if __name__ == "__main__":
    unittest.main()
