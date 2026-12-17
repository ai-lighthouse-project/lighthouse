"""Making a group's manager (`lighthouse.agents.context.building`): the policies config.toml names, plugins, each
group's settings -- and `lighthouse config`'s commands on them (lighthouse/cli/config.py).

Every test runs in a home of its own in a temporary directory; the real
~/.lighthouse is never touched."""

import os
import sqlite3
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.interface import FORMAT  # noqa: E402
from lighthouse.agents.context.manager import Manager  # noqa: E402
from lighthouse.agents.context import building as ag_home  # noqa: E402
import codex_items as codex  # noqa: E402
from lighthouse.agents.context.building import ConfigError, Home, group_toml  # noqa: E402
from lighthouse.cli.config import main as cli_main  # noqa: E402
from lighthouse.agents.context.ops import Ops  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402

MINE = '''
from lighthouse.agents.context.interface.policy import Context, Policy
from lighthouse.agents.context.policies.proactive_context_manager.events import EVENT_TYPES
from lighthouse.agents.context.store import operations as store
from channels import ch, on  # noqa: E402


class Everything(Policy):
    """Returns every row it can see: a policy of the user's own."""
    name = "everything"
    event_types = EVENT_TYPES

    def __init__(self, format, options):
        self.format, self.options = format, options

    def read(self, conn, read):
        rows = store.rows(conn, match=read.properties)
        return Context([r.payload for r in rows], [], None)
'''


class HomeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.saved = paths.TRACE_DIR, paths.HOME
        paths.HOME, paths.TRACE_DIR = self.root, os.path.join(self.root, "groups")
        ag_home._HOMES.clear()
        self.h = Home(self.root)

    def tearDown(self):
        paths.TRACE_DIR, paths.HOME = self.saved
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    def config(self, extra: str, replace: bool = False) -> None:
        """config.toml: the template plus `extra`, or `extra` alone."""
        self.h.ensure()
        with open(self.h.config_path, "w" if replace else "a") as fh:
            fh.write("\n" + textwrap.dedent(extra))

    def plugin(self, name: str, source: str) -> None:
        self.h.ensure()
        with open(os.path.join(self.h.plugins, name), "w") as fh:
            fh.write(source)


class RegistryTest(HomeBase):
    def test_a_new_home_lists_every_built_in(self):
        self.h.ensure()
        self.assertTrue(os.path.isdir(self.h.plugins))
        policies = self.h.policies()
        self.assertEqual(sorted(policies), ["proactive_context_manager"])
        self.assertEqual(self.h.default_pollers(), [])                                # a new group's context sources
        self.assertEqual(list(self.h.pollers()), [])                                   # no poller since step 21
        self.assertEqual(self.h.default_policy(), "proactive_context_manager")
        self.assertEqual(self.h.problems(), [])

    def test_plugins_and_variants(self):
        self.plugin("mine.py", MINE)
        self.config('''
            [context.policies.pcm_small]
            class = "lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager"
            options = { min_context_tokens = 5 }

            [context.policies.mine]
            file = "mine.py"
            class = "Everything"
            options = { depth = 2 }
        ''')
        self.assertEqual(self.h.problems(), [])
        policies, pollers = self.h.policies(), self.h.pollers()
        self.assertEqual((policies["pcm_small"].origin, policies["mine"].origin),
                         ("lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager", "mine.py:Everything"))
        self.assertEqual(pollers, {})                                            # none since step 21
        small = self.h.build_policy(policies["pcm_small"], {})
        self.assertEqual((small.name, small.config.min_context_tokens), ("proactive_context_manager", 5))
        self.assertEqual((small.jobs.factory, small.jobs.paths[-1]), ("lighthouse.agents.context.building:manager", self.h.plugins))
        self.assertIsNotNone(small.tokenizer)                                        # given by the home
        mine = self.h.build_policy(policies["mine"], {"depth": 3})
        self.assertEqual((mine.name, mine.options), ("everything", {"depth": 3}))   # the gatherer's options win

    def test_problems_are_named(self):
        self.config('''
            [groups]
            context_sources = "notices"

            [context.policies.odd]
            class = "lighthouse.agents.context.policies:NoSuchPolicy"
        ''', replace=True)
        problems = "\n".join(self.h.problems())
        self.assertIn("[groups] context_sources is not a list", problems)
        self.assertIn("NoSuchPolicy", problems)

    def test_a_policy_names_no_pollers(self):
        self.config('''
            [context.policies.pcm]
            class = "lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager"
            pollers = ["file_changes"]
        ''', replace=True)
        with self.assertRaisesRegex(ConfigError, "a policy has none"):
            self.h.policies()

    def test_a_new_group_gets_the_default_context_sources_whatever_its_policy(self):
        self.config('''
            [context]
            policy = "proactive_context_manager"
            [groups]
            context_sources = ["notices"]
        ''', replace=True)
        cfg = self.h.group("fresh")
        self.assertEqual((cfg.policy, cfg.context_sources), ("proactive_context_manager", ["notices"]))

    def test_bad_options_are_refused(self):
        self.config('''
            [context.policies.pcm]
            class = "lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager"
            options = { no_such_field = 1 }
        ''', replace=True)
        with self.assertRaises(ConfigError) as caught:
            self.h.build_policy(self.h.policies()["pcm"], {})
        self.assertIn("bad options", str(caught.exception))


class GathererTest(HomeBase):
    def test_a_gatherer_config_is_made_from_the_defaults_the_first_time(self):
        cfg = self.h.group("demo")
        self.assertEqual(cfg.path, os.path.join(self.root, "groups", "demo.toml"))
        self.assertEqual((cfg.policy, cfg.context_sources, cfg.options), ("proactive_context_manager", [], {}))
        with open(cfg.path, "a") as fh:
            fh.write("min_context_tokens = 7\n")                          # under [options]
        self.assertEqual(self.h.group("demo").options, {"min_context_tokens": 7})
        manager = self.h.manager("demo")
        self.assertIsInstance(manager, Manager)
        self.assertEqual(manager.policy.config.min_context_tokens, 7)
        self.assertIs(manager.policy.format, FORMAT)                         # ag messages, whatever the harness
        with self.assertRaises(ConfigError):
            self.h.group("never", create=False)

    def test_a_gatherer_keeps_its_policy(self):
        manager = codex.CodexItems(self.h.manager("demo"))
        manager.init("demo")
        manager.insert("demo", {"type": "message", "role": "user", "id": "u1",
                                "content": [{"type": "input_text", "text": "q"}]}, channel_id="t")
        manager.read("demo", 1, channel_id="t")                            # read with the default
        self.plugin("mine.py", MINE)                                       # a policy of another name
        self.config('''
            [context.policies.other]
            file = "mine.py"
            class = "Everything"
        ''')
        cfg = self.h.group("demo")
        cfg.policy = "other"
        self.h.write_group(cfg)
        with self.assertRaises(ConfigError) as caught:
            self.h.manager("demo")
        self.assertIn("keeps its policy", str(caught.exception))
        cfg.policy = "proactive_context_manager"                             # back: fine
        self.h.write_group(cfg)
        self.h.manager("demo")

    def test_the_module_functions(self):
        self.assertIsInstance(ag_home.manager("s1"), Manager)
        self.assertFalse(hasattr(ag_home, "pollers"))                         # nothing builds pollers (step 20)


class GroupPolicyTest(HomeBase):
    """Each group keeps its own policy, whatever the others' -- a home's groups share one database (step 21) -- as the
    context service answers a model call (its ops, each request's manager made by the home: `Home.manager`)."""

    def setUp(self):
        super().setUp()
        self.plugin("mine.py", MINE)
        self.config('''
            [context.policies.other]
            file = "mine.py"
            class = "Everything"
        ''')
        self.set_policy("a", "proactive_context_manager")
        self.set_policy("b", "other")
        self.ops = Ops(self.h.manager)
        self.asked = 0
        self.addCleanup(connection.release)               # this thread's connections to the test's home

    def set_policy(self, group: str, policy: str) -> None:
        cfg = self.h.group(group)
        cfg.policy = policy
        self.h.write_group(cfg)

    def call(self, group: str, channel: str) -> dict:
        """A model call of `channel` in `group`, its new user message in, as a hook sends it."""
        self.asked += 1
        return self.ops.rewrite(group=group, properties={"channel": channel},
                                events=[{"type": "user_message", "id": f"u{self.asked}",
                                         "payload": {"role": "user", "content": f"question {self.asked}"}}])

    def locked(self) -> tuple:
        return self.h.locked_policy("a"), self.h.locked_policy("b")

    def assertAnswered(self, got: dict) -> None:
        self.assertIsNotNone(got.get("context"), got.get("note"))
        self.assertIsInstance(got.get("read_id"), int, got)

    def assertRefused(self, got: dict) -> None:
        self.assertIsNone(got.get("context"))                                   # its messages sent unchanged
        self.assertIn("keeps its policy", got.get("note") or "")

    def test_groups_of_two_policies_read_in_turn_in_one_home(self):
        for _ in range(3):
            self.assertAnswered(self.call("a", "ca"))
            self.assertAnswered(self.call("b", "cb"))
        self.assertEqual(self.locked(), ("proactive_context_manager", "everything"))
        self.assertIsNone(self.h.locked_policy("c"))                            # never read: none yet

    def test_a_group_whose_own_policy_changed_is_refused(self):
        self.assertAnswered(self.call("a", "ca"))
        self.assertAnswered(self.call("b", "cb"))
        self.set_policy("b", "proactive_context_manager")                        # b's, not a's
        with self.assertRaisesRegex(ConfigError, "group b was read with policy 'everything'.*keeps its policy"):
            self.h.manager("b")
        self.assertRefused(self.call("b", "cb"))
        self.assertRefused(self.call("b", "new"))                               # any of its channels
        self.assertAnswered(self.call("a", "ca"))                               # the other group goes on
        self.set_policy("b", "other")                                           # back: fine
        self.assertAnswered(self.call("b", "cb"))

    def test_a_moved_actor_s_reads_stay_with_the_group_it_runs_in(self):
        """An actor moved to another group by its `group` record, its process not started again, makes its calls in
        the group it ran in, under that one's policy: its reads that group's, not its new one's."""
        self.assertAnswered(self.call("a", "ca"))
        self.ops.insert(group="a", properties={"channel": "ca"},
                        events=[{"type": "group", "id": "group:ca:moved", "payload": {"group": "b", "was": "a"}}])
        self.assertAnswered(self.call("a", "ca"))
        self.assertAnswered(self.call("b", "cb"))                               # b's own policy, its first read
        self.assertAnswered(self.call("a", "ca"))
        self.assertEqual(self.locked(), ("proactive_context_manager", "everything"))

    def test_a_file_from_before_keeps_each_group_s_own_latest_read(self):
        """A database from before groups kept their policies: each group's, once, the policy of its own latest read --
        of its channels, by their `group` records; a gap passed over."""
        self.assertAnswered(self.call("a", "ca"))
        self.assertAnswered(self.call("b", "cb"))
        self.assertAnswered(self.call("a", "ca2"))
        self.ops.gap(group="b", properties={"channel": "cb"})                   # b's latest: a gap, made by no policy
        connection.release()
        with sqlite3.connect(paths.context_db()) as conn:
            conn.execute("DROP TABLE _group_policies")
        conn.close()
        self.assertEqual(self.locked(), ("proactive_context_manager", "everything"))
        with sqlite3.connect(paths.context_db()) as conn:
            kept = conn.execute("SELECT group_name, policy FROM _group_policies ORDER BY group_name").fetchall()
        conn.close()
        self.assertEqual(kept, [("a", "proactive_context_manager"), ("b", "everything")])
        self.assertAnswered(self.call("b", "cb"))
        self.set_policy("a", "other")
        self.assertRefused(self.call("a", "ca"))


def cli(argv):
    """`lighthouse config ...` in this process, on the test's home (LIGHTHOUSE_HOME, as the command reads it)."""
    with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": paths.HOME}):
        return cli_main(argv)


class CliTest(HomeBase):
    def test_list_show_new(self):
        from contextlib import redirect_stdout
        from io import StringIO
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli(["list"]), 0)
        self.assertIn("proactive_context_manager", out.getvalue())
        self.assertIn("no problems", out.getvalue())
        with redirect_stdout(StringIO()):
            self.assertEqual(cli(["new", "demo", "--policy", "proactive_context_manager"]), 0)
            self.assertEqual(cli(["new", "demo"]), 1)                          # exists
            self.assertEqual(cli(["new", "x", "--policy", "nope"]), 1)
            self.assertEqual(cli(["new", "y", "--poller", "nope"]), 0)   # a context source's name: not checked here
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli(["show", "demo"]), 0)
        self.assertIn("policy:  proactive_context_manager", out.getvalue())


    def test_gatherers(self):
        from contextlib import redirect_stdout
        from io import StringIO
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli(["gatherers"]), 0)
        self.assertIn("no groups", out.getvalue())
        with redirect_stdout(StringIO()):
            self.assertEqual(cli(["new", "quiet", "--policy", "proactive_context_manager", "--no-pollers"]), 0)
        busy = codex.CodexItems(self.h.manager("busy"))
        busy.init("busy")
        for n, thread in ((1, "t1"), (2, "t2"), (3, "t1")):
            busy.insert("busy", {"type": "message", "role": "user", "id": f"u{n}",
                                 "content": [{"type": "input_text", "text": "q"}]}, channel_id=thread)
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli(["gatherers"]), 0)
        lines = out.getvalue().splitlines()
        self.assertEqual([l.split()[0] for l in lines[1:3]], ["busy", "quiet"])
        self.assertIn("proactive_context_manager", lines[2])
        self.assertIn("3 events", lines[3])                                   # the home's one log: every group's
        self.assertIn("channel 2", lines[3])                                  # two threads


class LlmProblemTest(HomeBase):
    def test_a_codex_model_needs_the_codex_sdk(self):
        import importlib.util
        from unittest import mock
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_LLM_MODEL": "codex/gpt-6-sol"}):
            with mock.patch.object(importlib.util, "find_spec", return_value=None):
                self.assertIn("pip install openai-codex", self.h.llm_problem())
            with mock.patch.object(importlib.util, "find_spec", return_value=object()):
                self.assertEqual(self.h.llm_problem(), "")
        for model in ("claude-code/sonnet", "gemini/gemini-3.8-flash", ""):
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_LLM_MODEL": model}):
                with mock.patch.object(importlib.util, "find_spec", return_value=None):
                    self.assertEqual(self.h.llm_problem(), "", model)

if __name__ == "__main__":
    unittest.main()
