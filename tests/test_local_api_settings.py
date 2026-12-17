"""ag's settings through AgentAPI (lighthouse/agents/service/handlers/settings.py): config.toml read as the agent layer
reads it (`config`: lighthouse/agents/execution/runtime/config.py's `read`), the model ag's policies call set by the real `ag model`
(`set_model`), a new gatherer's defaults and the file itself set (`set_defaults`, `save_config`), their refusals
AgentAPI's. (The system tier's config.* that call them, Settings' calls: the platform's tests.)"""

import json
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.model.errors import Invalid, Refused
from lighthouse.agents.protocols.agent_api import ModelSet  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.execution.runtime import config, launch  # noqa: E402
from lighthouse.agents.knowledge import feed  # noqa: E402
from test_platform_settings import SettingsBase  # noqa: E402

# An `ag` that will not set the model: says why, and exits 3.
#: The context code's command line, as the agent layer runs it (launch.py's `home_command`), refusing what it is asked.
REFUSING_HOME = [sys.executable, "-c", "import sys; sys.stderr.write('no such provider: nope\\n'); sys.exit(3)"]


class CallsBase(SettingsBase):
    """test_platform_settings.py's home of the test's own and the real ag, with LocalAgentAPI: its hub a real one, so a
    command's version is the count of what it rang."""

    def setUp(self):
        super().setUp()
        self.hub = feed.Hub()
        self.api = LocalAgentAPI(AgentParts(sessions=None, hub=self.hub))

    def config_file(self, text):
        with open(config.path(), "w", encoding="utf-8") as fh:
            fh.write(text)


class ConfigTest(CallsBase):
    def test_it_is_config_toml_as_the_settings_read_it(self):
        got = self.api.config()
        self.assertEqual(got, config.read())
        self.assertEqual((got["exists"], got["llm"]["model"], got["error"]), (False, "", ""))    # before ag ran here
        self.config_file('[context]\npolicy = "p"\n[context.policies.p]\n\n[context.model]\nmodel = "x/y"\n'
                         'key_env = "K"\n')
        got = self.api.config()
        self.assertEqual(got, config.read())
        self.assertEqual((got["exists"], got["llm"], got["policies"]),
                         (True, {"model": "x/y", "api_base": "", "key_env": "K"}, {"default": "p", "available": ["p", "proactive_context_manager"]}))   # the built-in by name

    def test_a_file_that_does_not_parse_says_why(self):
        self.config_file("[policies\n")
        got = self.api.config()
        self.assertTrue(got["exists"])
        self.assertTrue(got["error"])


class SetModelTest(CallsBase):
    def test_the_model_is_set_by_ag_which_makes_the_file(self):
        got = self.api.set_model("claude-code/haiku")
        self.assertIsInstance(got, ModelSet)
        self.assertEqual(got.v, self.hub.version)
        self.assertIn("model:     claude-code/haiku", got.said)
        now = self.api.config()
        self.assertTrue(now["exists"])
        self.assertEqual(now["llm"]["model"], "claude-code/haiku")
        self.assertIn("proactive_context_manager", now["policies"]["available"])

    def test_where_it_runs_and_its_key_are_set_and_removed(self):
        self.api.set_model("gemini/gemini-3.8-flash", api_base=" http://127.0.0.1:9/v1 ", key_env="MY_KEY")
        self.assertEqual(self.api.config()["llm"], {"model": "gemini/gemini-3.8-flash",
                                                    "api_base": "http://127.0.0.1:9/v1", "key_env": "MY_KEY"})
        self.api.set_model("gemini/gemini-3.8-flash", api_base="")              # "": removed; None: left as it is
        self.assertEqual(self.api.config()["llm"], {"model": "gemini/gemini-3.8-flash", "api_base": "",
                                                    "key_env": "MY_KEY"})

    def test_what_it_refuses(self):
        with self.assertRaisesRegex(Invalid, "name a model"):
            self.api.set_model("  ")
        with unittest.mock.patch.object(launch, "home_command", return_value=REFUSING_HOME):
            with self.assertRaisesRegex(Refused, "^no such provider: nope$"):              # ag's words
                self.api.set_model("nope/x")
        with unittest.mock.patch.object(launch, "home_command", return_value=[os.path.join(self.tmp.name, "no-ag")]):
            with self.assertRaisesRegex(Refused, "could not run ag"):
                self.api.set_model("claude-code/haiku")
        self.assertFalse(os.path.exists(config.path()))


class WriteTest(CallsBase):
    """A new gatherer's defaults and the file itself, written by the agent layer (config.py): what config.toml says
    after, and what is refused -- Invalid what ag does not take, Refused a file not as it was read, or none."""

    def test_defaults_are_set_in_the_file_as_it_was_read(self):
        with self.assertRaisesRegex(Refused, "no config.toml yet"):
            self.api.set_defaults(self.api.config()["version"], gatherer="work")
        self.api.set_model("claude-code/haiku")
        before = self.api.config()
        got = self.api.set_defaults(before["version"], pollers=[], gatherer="work")
        self.assertEqual(got, self.api.config())
        self.assertEqual((got["pollers"]["default"], got["cli"]["gatherer"]), ([], "work"))
        with self.assertRaisesRegex(Invalid, "no policy 'nope'"):
            self.api.set_defaults(got["version"], policy="nope")
        with self.assertRaisesRegex(Invalid, "a gatherer name can only contain"):
            self.api.set_defaults(got["version"], gatherer="a b")
        with self.assertRaisesRegex(Refused, "changed since it was loaded"):
            self.api.set_defaults(before["version"], gatherer="other")

    def test_a_source_the_file_names_whose_app_is_gone_is_kept_not_refused(self):
        """Step 40: a home whose [groups] names a context source no app has now (File activity, gone from Lighthouse)
        saves its defaults as Settings sends them -- the file's list back, with what changed -- the name kept as the
        file has it; a source it did not name, and none has, is refused as before."""
        self.api.set_model("claude-code/haiku")
        text = self.api.config()["text"].replace("context_sources = []", 'context_sources = ["gone_app"]')
        got = self.api.save_config(text, self.api.config()["version"])
        self.assertEqual((got["pollers"]["default"], got["pollers"]["available"]), (["gone_app"], []))
        got = self.api.set_defaults(got["version"], pollers=["gone_app"], gatherer="work")
        self.assertEqual((got["pollers"]["default"], got["cli"]["gatherer"]), (["gone_app"], "work"))
        with self.assertRaisesRegex(Invalid, "no context source other_app: the ones there are, none"):
            self.api.set_defaults(got["version"], pollers=["gone_app", "other_app"])
        got = self.api.set_defaults(got["version"], pollers=[])                  # taken off, as any
        self.assertEqual(got["pollers"]["default"], [])

    def test_the_harness_a_new_agent_starts_on_is_set_in_start(self):
        """Step 25: [start] harness, one of the harnesses Lighthouse has ("" none), shown as `cli`'s `harness`; read by the
        settings as written."""
        from lighthouse.agents.settings import agents as home_settings
        self.api.set_model("claude-code/haiku")
        self.assertEqual(self.api.config()["cli"]["harness"], "")
        got = self.api.set_defaults(self.api.config()["version"], harness="codex")
        self.assertEqual(got["cli"]["harness"], "codex")
        self.assertIn('harness = "codex"', got["text"])
        self.assertEqual(home_settings.start_harness(self.home), "codex")
        self.assertEqual(home_settings.cli(config.path())[0].harness, "codex")
        with self.assertRaisesRegex(Invalid, "no harness 'nope'"):
            self.api.set_defaults(got["version"], harness="nope")
        got = self.api.set_defaults(got["version"], harness="")
        self.assertEqual((got["cli"]["harness"], home_settings.start_harness(self.home)), ("", ""))

    def test_the_start_group_is_start_group_as_written(self):
        """Step 35: [start] group as written -- "default" where none is set, or there is no file; "." (one per
        terminal session) as written -- the group what starts at the list's top gets."""
        from lighthouse.agents.settings import agents as home_settings
        self.assertEqual(home_settings.start_group(self.home), "default")
        self.api.set_model("claude-code/haiku")
        self.assertEqual(home_settings.start_group(self.home), "default")
        got = self.api.set_defaults(self.api.config()["version"], gatherer="work")
        self.assertEqual(home_settings.start_group(self.home), "work")
        self.api.set_defaults(got["version"], gatherer=".")
        self.assertEqual(home_settings.start_group(self.home), ".")

    def test_the_file_is_saved_as_edited(self):
        self.api.set_model("claude-code/haiku")
        got = self.api.config()
        with self.assertRaisesRegex(Invalid, "doesn't parse"):
            self.api.save_config(got["text"] + "\n[broken", got["version"])
        with self.assertRaisesRegex(Refused, "changed since it was loaded"):
            self.api.save_config(got["text"], "stale")
        saved = self.api.save_config(got["text"].replace("claude-code/haiku", "claude-code/opus"), got["version"])
        self.assertEqual((saved, saved["llm"]["model"]), (self.api.config(), "claude-code/opus"))


if __name__ == "__main__":
    unittest.main()


class FirstGroupTest(CallsBase):
    """Step 35: as the agent service starts, a home with no group is given its start group ([start] group), and the
    home's log with it -- so an actor or an app on its own can be run under it at once -- and no other home is (the
    runtime's `first_group`, service/process.py's)."""

    def test_a_home_with_no_group_is_given_its_start_group_once(self):
        from lighthouse.agents.organization import members
        from lighthouse.agents.service import process
        self.assertEqual(members.group_names(every=True), [])
        self.assertEqual(process.first_group(self.api.parts), "default")
        self.assertEqual(members.group_names(), ["default"])
        self.assertTrue(os.path.exists(os.path.join(self.home, "log.db")), "its log made")
        self.assertIsNone(process.first_group(self.api.parts), "a home with a group: none again")
        self.assertEqual(members.group_names(), ["default"])

    def test_a_fresh_homes_first_agent_in_a_new_group_is_that_groups_and_launched_there(self):
        """(step 43, I6) The log has no group record yet and `default` is the home's one group: an agent started in
        `g1` is g1's -- its row's -- and its process starts under g1, never `default` (members.py's guess for a log
        with no record is not an agent's group)."""
        from lighthouse.agents.execution.runtime import agents, launch
        from lighthouse.agents.execution.runtime.registry import Sessions
        from lighthouse.agents.organization import members
        from lighthouse.agents.service import process
        self.assertEqual(process.first_group(self.api.parts), "default")
        made = Sessions().create("g1", self.home, harness="claude")
        members.insert("default", [{"type": "chat_sending", "id": f"chat_sending:{made.id}:1",   # (its first message,
                                    "properties": {"channel": made.id}, "payload": {"text": "hi"}}])   # before a record)
        self.assertEqual(members.now().get(made.id), "default")                  # (the guess: the case it was)
        self.assertEqual(members.now(records=True).get(made.id), None)           # (no record of it yet)
        got = agents.get(made.id)
        self.assertEqual((got.group, got.started_in), ("g1", "g1"))
        self.assertEqual(launch.launch_group(got), "g1")

    def test_the_start_group_as_written(self):
        from lighthouse.agents.execution.runtime import sessions
        from lighthouse.agents.organization import members
        self.config_file('[start]\ngroup = "work"\n')
        self.assertEqual((sessions.start_group(), self.api.start_options()["start_group"]), ("work", "work"))
        self.assertEqual(sessions.first_group(), "work")
        self.assertEqual(members.group_names(), ["work"])

    def test_none_for_one_group_per_session_or_a_home_with_a_group(self):
        from lighthouse.agents.execution.runtime import sessions
        from lighthouse.agents.organization import members
        self.config_file('[start]\ngroup = "."\n')
        self.assertIsNone(sessions.first_group())
        self.assertEqual(members.group_names(every=True), [])
        self.config_file('[start]\ngroup = "default"\n')
        sessions.new_group("lab")
        self.assertIsNone(sessions.first_group())
        self.assertEqual(members.group_names(), ["lab"])

    def test_one_that_fails_is_said_never_raised(self):
        from lighthouse.agents.execution.runtime import sessions
        from lighthouse.agents.service import process
        with unittest.mock.patch.object(sessions, "new_group", side_effect=sessions.SessionError("no")), \
                unittest.mock.patch("sys.stderr") as err:
            self.assertIsNone(process.first_group(self.api.parts))
        self.assertIn("the start group not made", "".join(str(c.args[0]) for c in err.write.call_args_list))
