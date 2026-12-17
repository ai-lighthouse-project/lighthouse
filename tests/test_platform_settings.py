"""ag's settings (lighthouse/agents/execution/runtime/config.py): config.toml read, a new gatherer's defaults and the file
itself written with its comments kept. Its model is set through AgentAPI, by the real `ag model`
(test_local_api_settings.py). (The system tier's config.* that do it, Settings' calls: the platform's tests.)"""

import os
import sys
import tempfile
import tomllib
import unittest
import unittest.mock

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution.runtime import config
from lighthouse.agents.knowledge import feed
from lighthouse.core import home
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SettingsBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        os.makedirs(self.home)
        self.patches = [unittest.mock.patch.multiple(home, HOME=self.home, LIGHTHOUSE=self.home),   # (one home: both its names)
                        unittest.mock.patch.dict(os.environ, {"PYTHONPATH": REPO})]
        for p in self.patches:
            p.start()
        for var, _ in config.LLM_ENV:
            os.environ.pop(var, None)

    def model_set(self, model):
        """The settings once ag's model is set by the real `ag model`, as the page sets it (AgentAPI's `set_model`):
        config.toml made, if there was none."""
        LocalAgentAPI(AgentParts(sessions=None, hub=feed.Hub())).set_model(model)
        return config.read()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()


class SetKeyTest(unittest.TestCase):
    TEXT = ('[context]\npolicy = "a"   # the policy # a new group gets\n\n[context.model]\nmodel = "x/y"\n\n'
            '[groups]\n# context_sources = ["old"]\ncontext_sources = ["f"]  # its context sources\n')

    def test_a_value_is_replaced_and_its_comment_kept(self):
        got = config.set_key(self.TEXT, "context", "policy", "b")
        self.assertIn('policy = "b"   # the policy # a new group gets', got)
        got = config.set_key(got, "groups", "context_sources", [])
        self.assertIn('# context_sources = ["old"]\ncontext_sources = []', got)
        self.assertIn("# its context sources", got)
        cfg = tomllib.loads(got)
        self.assertEqual((cfg["context"]["policy"], cfg["groups"]["context_sources"], cfg["context"]["model"]["model"]),
                         ("b", [], "x/y"))

    def test_a_missing_key_or_section_is_added(self):
        got = config.set_key(self.TEXT, "context.model", "api_base", 'http://h "q"')
        got = config.set_key(got, "start", "group", "work")
        cfg = tomllib.loads(got)
        self.assertEqual((cfg["context"]["model"]["api_base"], cfg["start"]["group"]), ('http://h "q"', "work"))


class SettingsTest(SettingsBase):
    def test_before_ag_ran_there_is_no_file(self):
        got = config.read()
        self.assertEqual((got["exists"], got["llm"]["model"]), (False, ""))
        with self.assertRaises(config.ConfigError):
            config.set_defaults(got["version"], group="g")

    def test_defaults_are_written_and_the_rest_kept(self):
        before = self.model_set("claude-code/haiku")
        got = config.set_defaults(before["version"], pollers=[], group=".")
        self.assertEqual((got["pollers"]["default"], got["cli"]["gatherer"]), ([], "."))
        self.assertEqual(len(got["text"].splitlines()), len(before["text"].splitlines()) + 3)  # [cli] and its key added
        self.assertIn("# the context sources a new group has on", got["text"])
        for bad in ({"policy": "nope"}, {"pollers": ["nope"]}, {"group": "a b"}):
            with self.assertRaises(config.BadSetting):                  # not one ag takes
                config.set_defaults(got["version"], **bad)

    def test_a_write_over_a_changed_file_or_one_that_does_not_parse_is_refused(self):
        got = self.model_set("claude-code/haiku")
        with self.assertRaises(config.BadSetting):
            config.save_text(got["text"] + "\n[broken", got["version"])
        with self.assertRaises(config.ConfigError) as stale:
            config.save_text(got["text"], "stale")
        self.assertNotIsInstance(stale.exception, config.BadSetting)    # the file's, not what was asked
        saved = config.save_text(got["text"].replace("claude-code/haiku", "claude-code/opus"), got["version"])
        self.assertEqual(saved["llm"]["model"], "claude-code/opus")


if __name__ == "__main__":
    unittest.main()
