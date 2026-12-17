"""Every harness is one plugin (DESIGN.md, "Step 20c": the harness, defined): its info and its parts, each part what
the contract says (lighthouse/agents/execution/harnesses/contract.py) -- present or not as its info says -- and its recordings,
beside it (<harness>/tests/: its runs, its runs with Esc, the screens its terminal drew as it started), replayed: each
run through the reducer and Chat's view, moment by moment, passing Chat's checks; each screen's menu read by its
terminal. A new harness, or one of the
user's own, gets these checks by being in the registry and having recordings."""

import inspect
import os
import shutil
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_replay  # noqa: E402
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses import contract, registry  # noqa: E402
from lighthouse.agents.model.harness import HarnessInfo  # noqa: E402
from lighthouse.utils.terminal.screen import Screen  # noqa: E402

PARTS = {"launcher": contract.Launcher, "terminal": contract.Terminal, "transcript": contract.Transcript,
         "record": contract.Record, "calls": contract.Calls, "files": contract.Files}


def members(protocol) -> set:
    return {n for n, _ in inspect.getmembers(protocol) if not n.startswith("_")} | \
        set(getattr(protocol, "__annotations__", {}))


def setUpModule():
    unittest.enterModuleContext(chat_replay.own_home())


class ContractTest(unittest.TestCase):
    def test_each_harness_is_a_plugin_of_the_contract(self):
        for name in harnesses.HARNESSES:
            with self.subTest(name):
                p = registry.get(name)
                self.assertIsInstance(p.info, HarnessInfo)
                self.assertEqual(p.info.name, name)
                self.assertEqual(p.terminal is not None, p.info.terminal)          # by its info, never by probing
                self.assertEqual(p.calls is not None, bool(harnesses.get(name).hook))
                for part, protocol in PARTS.items():
                    got = getattr(p, part)
                    if got is not None:
                        missing = sorted(m for m in members(protocol) if not hasattr(got, m))
                        self.assertEqual(missing, [], part)

    def test_one_plugin_a_harness_a_process(self):
        self.assertIs(registry.get("claude"), registry.get("claude"))
        self.assertIs(registry.harness("claude"), harnesses.HARNESSES["claude"])
        from lighthouse.agents.execution.harnesses.claude import adaptor, hook
        self.assertIs(adaptor.HARNESS, harnesses.HARNESSES["claude"])       # the hook's and the adaptor's: the same
        self.assertIs(hook.ClaudeHook.harness, harnesses.HARNESSES["claude"])

    def test_a_harness_of_the_user_s_own_is_named_by_its_settings(self):
        """No register(): the home's settings name it -- `class = "file.py:Class"`, or `file` and `class` -- so every
        process that reads harnesses (the agent service, a hook server, the context worker) finds it."""
        self.assertFalse(hasattr(harnesses, "register"))
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, "mine.py"), "w") as fh:
                fh.write(textwrap.dedent('''
                    from lighthouse.agents.execution.harnesses import Harness
                    class Mine(Harness):
                        name, label, headless = "mine", "Mine", "turn"
                        def items(self, history):
                            return list(history)
                        def read(self, items):
                            return []
                '''))
            with open(os.path.join(home, "config.toml"), "w") as fh:
                fh.write('[harnesses.mine]\nfile = "mine.py"\nclass = "Mine"\n\n'
                         '[harnesses.yours]\nclass = "mine.py:Mine"\n')
            got = registry.load(home)
            self.assertEqual([n for n in got if n not in harnesses.HARNESSES], ["mine", "yours"])
            plugin = registry.get("mine", home)
            self.assertEqual((plugin.info.label, plugin.info.terminal, plugin.terminal, plugin.calls),
                             ("Mine", False, None, None))           # absent parts, as its info says
            self.assertIsNone(registry.get("nobody's", home))

    def test_each_part_has_a_base_and_a_harness_is_its_parts(self):
        from lighthouse.agents.execution.harnesses import base
        for name, h in harnesses.HARNESSES.items():
            with self.subTest(name):
                for b in (base.InfoBase, base.LauncherBase, base.TranscriptBase, base.RecordBase, base.CallsBase,
                          base.FilesBase, base.TerminalBase):
                    self.assertIsInstance(h, b)


class RecordingsTest(unittest.TestCase):
    """Every harness's recordings replayed (module doc)."""

    def test_the_harnesses_have_recordings(self):
        self.assertGreaterEqual(len(chat_replay.recordings("chat_runs")), 5)
        self.assertTrue(chat_replay.recordings("menus", ".txt"))

    @unittest.skipUnless(shutil.which("node"), "Chat's backend runs on Node")
    def test_each_run_replays_through_the_reducer_and_chat_s_view_passing_its_checks(self):
        import chat_backend
        from chat_check import check
        from lighthouse.agents.knowledge.state import follow
        for name in sorted(chat_replay.recordings("chat_runs")):
            with self.subTest(name):
                run = chat_replay.load(name)
                be = chat_backend.backend()
                be.forget(run["channel"])
                views, states = [], {}
                for m in chat_replay.moments(run):
                    if m.below:
                        be.forget(run["channel"])
                    states = follow.replayed(m.conn, [run["channel"]], registry.info)   # the reducer's, from the log
                    v = be.view(m.conn, run["channel"], (m.session or {}).get("session"), m.at, mode="follow")
                    v.pop("_took", None)
                    views.append((m.at, v))
                self.assertIn(run["channel"], states)                                   # (at its end: it has one)
                sends = tuple(a["at"] for a in run["actions"] if a["what"] == "key Enter")
                self.assertEqual(check(views, sends=sends), [])

    def test_each_screen_a_terminal_drew_as_it_started_reads_as_a_menu(self):
        for name, path in sorted(chat_replay.recordings("menus", ".txt").items()):
            with self.subTest(name):
                h = harnesses.get({"agy": "antigravity"}.get(name.split("-")[0], name.split("-")[0]))
                screen = Screen(110, 34)
                with open(path, encoding="utf-8") as fh:
                    screen.feed(("\x1b[?25l" + fh.read().rstrip("\n").replace("\n", "\r\n")).encode())
                shown = h.menu_shown(screen)
                self.assertTrue(shown and shown.get("options"), name)


if __name__ == "__main__":
    unittest.main()
