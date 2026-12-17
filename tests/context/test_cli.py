"""ag, the command line (cli/), whatever the harness: its own settings (the
[cli] section of config.toml), named gatherers, its options, the harnesses it
runs -- a built-in one's class by its name, one of the user's own by the class
its section names -- and the one launch path's check that the policy takes what
the adaptor and the pollers output. Each harness's launch is tested in
test_<harness>_launch.py, and where things may live in test_layout.py; the
harnesses are not run."""

import json
import os
import subprocess
import re
import sys
import tempfile
import unittest
from unittest import mock

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import config, main
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses import launching
from lighthouse.agents.execution.model_calls.relays import HookServers
from lighthouse.agents.execution.harnesses.launching import Run
from cli_home import Home

HARNESS = '''
from lighthouse.agents.execution.harnesses.base import Named
from lighthouse.agents.execution.harnesses.launching import Launch

class Echo(Named):
    """A stand-in harness of the user's own: echoes what it would run. `launched` says it ran."""
    adaptor = "echo_adaptor:Plain"
    defaults = {"command": ["echo"], "env": {}}
    launched = []

    def launch(self, run, settings, home):
        Echo.launched.append(run)
        return Launch([*run.command, "via", run.adaptor, *run.args], run.env, ["echo set up"])

class Odd(Echo):
    adaptor = "echo_adaptor:Odd"

class Threaded(Echo):
    adaptor = "echo_adaptor:Threaded"

class Tagged(Echo):
    adaptor = "echo_adaptor:Tagged"

class Unadapted(Echo):
    adaptor = ""

class Unlaunched(Named):
    adaptor = "echo_adaptor:Plain"
    defaults = {"command": ["echo"], "env": {}}
'''

ADAPTOR = '''
from lighthouse.agents.execution.model_calls.adaptor import AG, Adaptor

class Plain(Adaptor):
    name, outputs, accepts = "plain", ("user_message", "agent_message"), ("user_message", "agent_message", AG)
    def to_events(self, messages): return []
    def to_messages(self, context, messages): return []

class Odd(Plain):
    name, outputs = "odd", ("user_message", "hologram")

class Threaded(Plain):
    name, properties = "threaded", ("channel",)

class Tagged(Plain):
    name, properties = "tagged", ("channel", "user")
'''


NARROW = '''from lighthouse.agents.context.policies.proactive_context_manager import ProactiveContextManager
from lighthouse.agents.context.policies.proactive_context_manager.events import ENVIRONMENT_UPDATE, EVENT_TYPES


class Narrow(ProactiveContextManager):
    """A policy without environment_update: the file_changes poller is not for it."""
    name = "narrow"
    event_types = tuple(t for t in EVENT_TYPES if t.name != ENVIRONMENT_UPDATE)
'''


def add_narrow(home: str) -> None:
    """A second policy in the home's catalog, `narrow`, from a plugin: one that does not take
    what the shipped poller outputs."""
    config.ensure()
    os.makedirs(os.path.join(home, "plugins"), exist_ok=True)
    with open(os.path.join(home, "plugins", "narrow.py"), "w") as fh:
        fh.write(NARROW)
    with open(config.path(), "a") as fh:
        fh.write('\n[context.policies.narrow]\nfile = "narrow.py"\nclass = "Narrow"\n')


def set_entry(harness: str, key: str, value: str) -> None:
    """In config.toml, `key = value` in [harnesses.<harness>] (the line replaced, or added)."""
    with open(config.path()) as fh:
        text = fh.read()
    head = f"[harnesses.{harness}]\n"
    start = text.index(head) + len(head)
    end = text.find("\n[", start)
    end = len(text) if end < 0 else end
    block = text[start:end]
    line = re.compile(rf"^{key}\s*=.*$", re.M)
    block = line.sub(f"{key} = {value}", block) if line.search(block) else f"{key} = {value}\n" + block
    with open(config.path(), "w") as fh:
        fh.write(text[:start] + block + text[end:])


class WithPlugins(Home):
    """A home, with a stand-in harness's classes (a harness of the user's own) and its adaptors importable."""

    def setUp(self):
        super().setUp()
        self.mods = tempfile.mkdtemp()
        for name, source in (("echo_harness.py", HARNESS), ("echo_adaptor.py", ADAPTOR)):
            with open(os.path.join(self.mods, name), "w") as fh:
                fh.write(source)
        sys.path.insert(0, self.mods)
        self.addCleanup(sys.path.remove, self.mods)
        for mod in ("echo_harness", "echo_adaptor"):
            self.addCleanup(sys.modules.pop, mod, None)

    def add_harness(self, name: str, cls: str = "echo_harness:Echo", **keys):
        """[harnesses.<name>] naming its class (none: `cls` ""), and any other keys given."""
        config.ensure()
        lines = [f"[harnesses.{name}]"] + ([f'class = "{cls}"'] if cls else [])
        lines += [f'{k} = "{v}"' for k, v in keys.items()]
        with open(config.path(), "a") as fh:
            fh.write("\n" + "\n".join(lines) + "\n")


class Harnesses(WithPlugins):
    def test_the_shipped_harnesses_are_written_into_the_config(self):
        entries = config.load()["harnesses"]
        self.assertEqual(sorted(entries), ["antigravity", "claude", "codex", "opencode", "pi"])
        for name, entry in entries.items():
            self.assertFalse(set(entry) & {"launcher", "adaptor", "class"}, name)     # its class: by its name
            self.assertEqual(entry, harnesses.get(name).defaults, name)

    def test_a_config_with_a_start_but_no_harnesses_offers_the_built_in_ones(self):
        """A client's home split from the shared settings: its config.toml has [start] and no [harnesses] -- `ensure`
        then adds no template, and the command offered no harness ("no command 'claude'")."""
        config.ensure()
        with open(config.path(), "w") as fh:
            fh.write('[start]\ngroup = "default"\nharness = "claude"\n')
        entries = config.load()["harnesses"]
        self.assertEqual(sorted(entries), ["antigravity", "claude", "codex", "opencode", "pi"])
        for name, entry in entries.items():
            self.assertEqual(entry, harnesses.get(name).defaults, name)
        self.assertEqual(sorted(main._harness_names()), sorted(entries))
        with open(config.path()) as fh:
            self.assertNotIn("[harnesses", fh.read())                  # (read as the built-ins, never written)
        self.add_harness("echo")                                        # one written: the file's alone, as before
        self.assertEqual(sorted(config.load()["harnesses"]), ["echo"])

    def test_any_harness_in_the_config_runs(self):
        self.add_harness("echo")
        code, out, err = self.run_ag("--dry-run", "echo", "hi")
        self.assertEqual(code, 0, err)
        held = os.environ.get("PYTHONPATH")
        pythonpath = os.pathsep.join(p for p in (held, launching.PYLIB) if p)   # agapps, for the agent's own Python
        self.assertEqual(out.strip(), f"PYTHONPATH={pythonpath} echo via echo_adaptor:Plain hi")

    def test_the_agent_s_python_is_given_agapps_after_what_its_pythonpath_holds_once(self):
        pylib = launching.PYLIB
        self.assertEqual(launching.with_pylib(None), pylib)
        self.assertEqual(launching.with_pylib(f"/a{os.pathsep}/b"), os.pathsep.join(["/a", "/b", pylib]))
        self.assertEqual(launching.with_pylib(f"{pylib}{os.pathsep}/a"), f"{pylib}{os.pathsep}/a")   # once
        self.assertTrue(os.path.isfile(os.path.join(pylib, "agapps.py")))

    def test_a_policy_that_does_not_take_the_adaptor_s_outputs_is_refused_before_anything_runs(self):
        self.add_harness("odd", "echo_harness:Odd")
        code, out, err = self.run_ag("--dry-run", "odd", "hi")
        self.assertEqual(code, 1)
        self.assertIn("adaptor odd outputs: hologram", err)
        self.assertIn("proactive_context_manager takes: user_message", err)
        from echo_harness import Echo
        self.assertEqual((out, Echo.launched), ("", []))

    def test_the_properties_an_adaptor_sets_must_be_the_policy_s(self):
        self.add_harness("threaded", "echo_harness:Threaded")
        self.add_harness("tagged", "echo_harness:Tagged")
        code, _, err = self.run_ag("--dry-run", "--no-pollers", "--group", "p1", "threaded", "hi")
        self.assertEqual(code, 0, err)                                   # the policy's types declare the channel
        code, _, err = self.run_ag("--dry-run", "--no-pollers", "--group", "p2", "tagged", "hi")
        self.assertEqual(code, 1)
        self.assertIn("adaptor tagged sets user on user_message, which declares channel, cwd", err)
        self.assertIn("proactive_context_manager takes: user_message (channel*, cwd)", err)

    def test_a_required_property_must_be_set_by_whoever_sends_the_type(self):
        contract = {"policy": "strict", "pollers_from": "given",
                    "event_types": [{"name": "user_message", "properties": [{"name": "channel", "required": True}]},
                                    {"name": "agent_message", "properties": []},
                                    {"name": "tick", "properties": [{"name": "channel", "required": True}]}],
                    "pollers": {"clock": ["tick"]}, "poller_properties": {"clock": ["poller"]}}
        with mock.patch.object(launching, "contract", lambda *a, **k: json.loads(json.dumps(contract))), \
                mock.patch.object(launching, "adaptor_declarations",
                                  lambda spec: {"name": "plain", "outputs": ["user_message", "agent_message"],
                                                "accepts": [], "properties": []}):
            problems = launching.contract_problems("x:Y", None, self.home)
        text = "\n".join(problems)
        self.assertIn("adaptor plain does not set channel, which user_message requires", text)
        self.assertIn("poller clock does not set channel, which tick requires", text)
        self.assertIn("poller clock sets poller on tick, which declares channel", text)
        self.assertNotIn("agent_message requires", text)
        self.assertIn("strict takes: user_message (channel!), agent_message, tick (channel!)", text)

    def test_a_gatherer_s_pollers_are_names_any_policy_takes(self):
        """Since step 20 nothing is built of a poller (an app's context source takes the file poller's place): a gatherer's `pollers` say whether it has the default sources, and any policy runs with them."""
        self.add_harness("echo")
        add_narrow(self.home)
        code, _, err = self.run_ag("--dry-run", "--group", "y", "--policy", "narrow", "echo")
        self.assertEqual(code, 0, err)                                                   # file_changes, by default
        code, out, err = self.run_ag("--dry-run", "--group", "y", "--policy", "narrow", "--no-pollers", "echo")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.run_ag("--dry-run", "--group", "y", "--no-pollers", "--poller", "file_changes",
                                     "echo")[0], 1)
        main.prepare_group("z", "proactive_context_manager", [],
                           none=True)                           # what a real run does first
        self.assertIn("context_sources = []", open(os.path.join(self.home, "groups", "z" + ".toml")).read())
        main.prepare_group("z", "proactive_context_manager", [],
                           none=True)                           # the same again: fine
        with self.assertRaisesRegex(main.AgError, "exists with context sources -"):
            main.prepare_group("z", None, ["file_changes"])

    def test_a_harness_may_not_take_one_of_ag_s_own_names(self):
        for name in ("stop", "gatherers", "home"):
            self.add_harness(name)
            code, _, err = self.run_ag("--dry-run", "codex", "hi")          # any command: the config is refused
            self.assertEqual(code, 1, name)
            self.assertIn(f"[harnesses.{name}]: {name} is a lighthouse command", err)
            with open(config.path()) as fh:
                text = fh.read()
            with open(config.path(), "w") as fh:
                fh.write(text.replace(f"[harnesses.{name}]", "[harnesses.renamed_" + name + "]"))

    def test_the_home_s_gatherer_commands_at_the_top(self):
        # `lighthouse config`'s commands, in this process: what they made, said and their exit codes
        self.assertEqual(self.run_ag("new", "made", "--no-pollers")[0], 0)      # lighthouse config new
        self.assertTrue(os.path.exists(os.path.join(self.home, "groups", "made" + ".toml")))
        self.assertEqual(self.run_ag("new", "made")[0], 1)                       # exists, as lighthouse config new says
        self.assertEqual((self.run_ag("gatherers")[0], self.run_ag("show", "made")[0]), (0, 0))
        self.assertIn("made", self.run_ag("gatherers")[1])

    def test_a_harness_of_one_s_own_is_its_class(self):
        self.add_harness("noclass", "")                                     # not a built-in one, and no class named
        self.add_harness("noadaptor", "echo_harness:Unadapted")
        self.add_harness("nolaunch", "echo_harness:Unlaunched")
        self.add_harness("broken", "no_such_module:Nope")
        self.assertIn("no harness 'noclass'", self.run_ag("--dry-run", "noclass")[2])
        self.assertIn("names no adaptor", self.run_ag("--dry-run", "noadaptor")[2])
        self.assertIn("cannot be started here", self.run_ag("--dry-run", "nolaunch")[2])
        self.assertIn("cannot be loaded", self.run_ag("--dry-run", "broken")[2])

    def test_a_harness_of_one_s_own_by_its_file(self):
        """`class = "file.py:Class"`: the file relative to the home (its plugins' folder, as a policy's)."""
        os.makedirs(os.path.join(self.home, "plugins"), exist_ok=True)
        with open(os.path.join(self.home, "plugins", "mine.py"), "w") as fh:
            fh.write(HARNESS)
        self.add_harness("mine", "plugins/mine.py:Echo")
        code, out, err = self.run_ag("--dry-run", "mine", "hi")
        self.assertEqual(code, 0, err)
        self.assertTrue(out.strip().endswith("echo via echo_adaptor:Plain hi"), out)

    def test_a_launcher_or_an_adaptor_named_as_before_is_refused_naming_the_key_and_its_file(self):
        """Before step 17 config.toml named each harness's launcher and adaptor by their modules; those are gone, and
        a built-in harness's class is found by its name. A section that still names one is an error as ag starts --
        any command, the platform's start of an agent too -- naming the key and the file it names."""
        config.ensure()
        set_entry("codex", "launcher", '"ag.integrations.harnesses.codex.setup.launch:CodexLauncher"')
        code, out, err = self.run_ag("--dry-run", "pi")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("[harnesses.codex] launcher = 'ag.integrations.harnesses.codex.setup.launch:CodexLauncher' "
                      f"names {os.path.join(launching.REPO, 'ag', 'integrations', 'harnesses', 'codex', 'setup', 'launch.py')}, "
                      "which does not exist", err)
        with self.assertRaises(launching.LaunchError) as raised:
            launching.launch("codex", Run([], [], {}, "g", self.tmp, dry_run=True), self.home)
        self.assertIn("[harnesses.codex] launcher", str(raised.exception))
        with open(config.path()) as fh:
            text = fh.read()
        with open(config.path(), "w") as fh:
            fh.write(text.replace('launcher = "ag.integrations.harnesses.codex.setup.launch:CodexLauncher"\n', ""))
        set_entry("pi", "adaptor", '"ag/integrations/harnesses/pi/adaptor/adaptor.ts:PiAdaptor"')
        code, _, err = self.run_ag("--dry-run", "pi")
        self.assertEqual(code, 1)
        self.assertIn(f"[harnesses.pi] adaptor = 'ag/integrations/harnesses/pi/adaptor/adaptor.ts:PiAdaptor' names "
                      f"{os.path.join(launching.REPO, 'ag', 'integrations', 'harnesses', 'pi', 'adaptor', 'adaptor.ts')}, "
                      "which does not exist", err)

    def test_a_stand_in_set_as_before_launches_nothing(self):
        """LIGHTHOUSE_COMMAND stood a stand-in in every harness's place before step 17 (a dry run on a copied home): no longer
        read, and where it is set without the stub, nothing is launched at all -- never the real harness."""
        self.add_harness("echo")
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_COMMAND": "sleep 600"}):
            os.environ.pop("LIGHTHOUSE_STUB_HARNESS", None)
            code, out, err = self.run_ag("--dry-run", "echo", "hi")
            self.assertEqual((code, out), (1, ""))
            self.assertIn("LIGHTHOUSE_COMMAND is set, which no longer stands a stand-in", err)
            from echo_harness import Echo
            self.assertEqual(Echo.launched, [])
            with mock.patch.dict(os.environ, {"LIGHTHOUSE_STUB_HARNESS": "1"}):
                code, out, err = self.run_ag("--dry-run", "echo", "hi")
            self.assertEqual(code, 0, err)
            self.assertIn("stand_in.py --group default echo hi", out)

    def test_a_harness_the_config_does_not_name(self):
        code, _, err = self.run_ag("vim")
        self.assertEqual(code, 1)
        self.assertIn("claude, codex, antigravity, pi, opencode", err)


class Options(WithPlugins):
    def test_command_and_env_come_from_the_harness_s_entry(self):
        config.ensure()
        set_entry("pi", "command", '["/opt/pi"]')
        set_entry("pi", "env", '{ PI_X = "1" }')
        with open(config.path()) as fh:
            text = fh.read()
        with open(config.path(), "w") as fh:
            fh.write(text.replace('group = "default"', 'group = "always"', 1))
        code, out, err = self.run_ag("--dry-run", "pi")
        self.assertEqual(code, 0, err)
        self.assertIn("--ag-gatherer always", out)
        self.assertIn("PI_X=1", out)
        self.assertIn("/opt/pi -e", out)

    def test_quiet_runs_the_same_without_ag_s_notes_but_with_its_warnings(self):
        self.add_harness("echo")
        code, out, err = self.run_ag("--dry-run", "echo", "hi")
        self.assertEqual(code, 0, err)
        self.assertIn("lighthouse: echo set up\nlighthouse: group default", err)
        quiet = self.run_ag("--dry-run", "--quiet", "echo", "hi")
        self.assertEqual(quiet[:2], (0, out))
        self.assertNotIn("set up", quiet[2])
        self.assertNotIn("group default", quiet[2])
        self.assertIn("no LLM model set", quiet[2])                         # a warning is not a note

    def test_a_channel_is_handed_to_the_launcher(self):
        """`--channel`: the channel its session is kept in, chosen by its starter (the platform's id for an actor whose
        harness picks its own id at its first call): the launcher names it in the hook's URL."""
        self.add_harness("echo")
        launched = lambda: sys.modules["echo_harness"].Echo.launched[-1].channel     # noqa: E731
        code, _, err = self.run_ag("--dry-run", "--channel", "dash-1", "echo", "hi")
        self.assertEqual((code, launched()), (0, "dash-1"), err)
        self.assertEqual((self.run_ag("--dry-run", "echo", "hi")[0], launched()), (0, None))

    def test_a_resumed_session_s_channel_found_where_a_platform_kept_it(self):
        """Its turns' `model_call`s name the harness's own session where it is kept under another id (`--channel`):
        resumed by hand, `ag codex resume <thread>`, it is kept there still."""
        import sqlite3
        config.ensure()
        conn = sqlite3.connect(os.path.join(config.home(), "log.db"))
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, event_type_id INTEGER NOT NULL, payload_json TEXT NOT NULL,
              p_channel TEXT);
            INSERT INTO event_types (name) VALUES ('model_call');
            INSERT INTO events (event_type_id, payload_json, p_channel) VALUES (1, '{"kind": "turn", "run": "1"}', 't0');
            INSERT INTO events (event_type_id, payload_json, p_channel) VALUES (1, '{"kind": "turn", "session": "t1"}', 'dash-1');""")
        conn.commit()
        conn.close()
        self.assertEqual(launching.paired_channel(config.home(), "g", "t1"), "dash-1")
        self.assertIsNone(launching.paired_channel(config.home(), "g", "t0"))     # kept under its own id
        self.assertEqual(launching.paired_channel(config.home(), "none", "t1"), "dash-1")   # one log: any group's
        self.assertIsNone(launching.paired_channel(os.path.join(self.tmp, "no-home"), "g", "t1"))     # no log

    def test_bad_gatherers_and_policies_without_one(self):
        self.assertEqual(self.run_ag("--dry-run", "--group", "a/b", "pi")[0], 1)
        code, _, err = self.run_ag("--dry-run", "--group", ".", "--policy", "proactive_context_manager", "pi")
        self.assertEqual(code, 1)
        self.assertIn("--group .", err)
        self.assertEqual(self.run_ag("--nope", "pi")[0], 1)


class DefaultGatherer(Home):
    def gatherer_given_pi(self, *args):
        code, out, err = self.run_ag("--dry-run", *args, "pi")
        self.assertEqual(code, 0, err)
        found = re.search(r"--ag-gatherer (\S+)", out)
        return found and found.group(1)

    def set_cli_gatherer(self, value: str) -> None:
        config.ensure()
        with open(config.path()) as fh:
            text = fh.read()
        with open(config.path(), "w") as fh:
            fh.write(re.sub(r'^group = .*$', f"group = {value}", text, count=1, flags=re.M))

    def test_every_run_files_into_the_default_gatherer(self):
        self.assertEqual(self.gatherer_given_pi(), "default")
        self.assertEqual(self.gatherer_given_pi("--group", "demo"), "demo")
        self.assertIsNone(self.gatherer_given_pi("--group", "."))                    # one per session

    def test_cli_gatherer_sets_it(self):
        self.set_cli_gatherer('"."')
        self.assertIsNone(self.gatherer_given_pi())
        self.assertEqual(self.gatherer_given_pi("--group", "demo"), "demo")
        self.set_cli_gatherer('""')                                                   # as ag wrote it before
        self.assertEqual(self.gatherer_given_pi(), "default")


class GathererFromTheShell(Home):
    def test_ag_gatherer_is_not_read_or_passed_on(self):
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_GROUP": "stale"}):
            code, out, err = self.run_ag("--dry-run", "pi", "-p", "hi")
        self.assertEqual(code, 0, err)
        self.assertNotIn("stale", out)
        self.assertIn("LIGHTHOUSE_GROUP is ignored", err)
        self.assertNotIn("LIGHTHOUSE_GROUP", launching.launch("pi", Run([], [], {"LIGHTHOUSE_GROUP": "x"}, None, self.tmp,
                                                                  dry_run=True), config.home()).env)


class Gatherers(Home):
    def test_a_named_gatherer_made_with_its_policy_then_checked(self):
        add_narrow(self.home)
        main.prepare_group("mine", "narrow", [], none=True)
        shown = self.run_ag("show", "mine")[1]
        self.assertIn("policy:  narrow", shown)
        main.prepare_group("mine", "narrow", [], none=True)                               # the same: fine
        with self.assertRaisesRegex(main.AgError, "exists with policy narrow"):
            main.prepare_group("mine", "proactive_context_manager", [])
        with self.assertRaisesRegex(main.AgError, "no policy"):
            main.prepare_group("other", "nonesuch", [])


class Config(Home):
    def test_an_entry_over_its_class_s_defaults(self):
        codex = harnesses.get("codex")
        self.assertEqual(launching.settings(codex, config.load()["harnesses"]["codex"])["port"], 4013)
        set_entry("codex", "port", "5000")
        set_entry("codex", "command", '"/bin/codex"')
        with open(config.path()) as fh:                                  # a key left out: the class's default
            text = fh.read()
        with open(config.path(), "w") as fh:
            fh.write(text.replace('provider = ""', "", 1))
        got = launching.settings(codex, config.load()["harnesses"]["codex"])
        self.assertEqual((got["port"], got["command"], got["provider"]), (5000, ["/bin/codex"], ""))
        with open(config.path(), "w") as fh:
            fh.write("[cli\n")
        with self.assertRaises(config.ConfigError):
            config.load()



#: A home's config.toml as ag wrote it before step 17 (the user's, its secrets aside): every harness named by its
#: launcher's and adaptor's modules, beside its own settings.
BEFORE_17 = '''
[start]
group = "default"

[harnesses.codex]
launcher = "ag.integrations.harnesses.codex.setup.launch:CodexLauncher"
adaptor = "ag.integrations.harnesses.codex.adaptor.adaptor:CodexAdaptor"
command = ["codex"]
provider = ""
port = 4013
log_dir = ""
env = {}

[harnesses.pi]
launcher = "ag.integrations.harnesses.pi.setup.launch:PiLauncher"
adaptor = "ag/integrations/harnesses/pi/adaptor/adaptor.ts:PiAdaptor"
command = ["pi"]
env = {}

[harnesses.opencode]
launcher = "ag.integrations.harnesses.opencode.setup.launch:OpencodeLauncher"
adaptor = "ag/integrations/harnesses/opencode/adaptor/adaptor.ts:OpencodeAdaptor"
command = ["opencode"]
env = {}

[harnesses.claude]
launcher = "ag.integrations.harnesses.claude.setup.launch:ClaudeLauncher"
adaptor = "ag.integrations.harnesses.claude.adaptor.adaptor:ClaudeAdaptor"
command = ["claude"]
upstream = ""
port = 4113
log_dir = ""
trace_root = ""
system_messages = ""
env = {}

[harnesses.antigravity]
launcher = "ag.integrations.harnesses.antigravity.setup.launch:AntigravityLauncher"
adaptor = "ag.integrations.harnesses.antigravity.adaptor.adaptor:AntigravityAdaptor"
command = ["agy", "--model", "gemini-4-argon-high", "--dangerously-skip-permissions"]
port = 4213
env = { GEMINI_API_KEY = "not-a-key" }
'''


def rewritten(text: str) -> str:
    """config.toml as the restart after step 17 rewrites it: in each [harnesses.<h>] section the `launcher` and
    `adaptor` lines taken out; every other line, and every other section, as it was."""
    out, harness = [], False
    for line in text.splitlines(keepends=True):
        if line.startswith("["):
            harness = line.startswith("[harnesses.")
        if harness and re.match(r"^(launcher|adaptor)\s*=", line):
            continue
        out.append(line)
    return "".join(out)


class RewrittenConfigTest(Home):
    """The restart after step 17 rewrites the user's config.toml (`rewritten`): before it, every command is refused,
    naming each key and the file it names; after it, every harness starts, by its name alone, as before."""

    def setUp(self):
        super().setUp()
        config.ensure()                                    # the context manager's own sections, as the home made them
        with open(config.path()) as fh:
            text = fh.read()
        self.before = text[:text.index("\n# ================================================================ start and harnesses")] + BEFORE_17
        with open(config.path(), "w") as fh:
            fh.write(self.before)
        self.bin = os.path.join(self.tmp, "bin")          # each harness's command a stand-in: none of them real
        os.makedirs(self.bin)
        for name in ("claude", "codex", "agy", "pi", "opencode"):
            with open(os.path.join(self.bin, name), "w") as fh:
                fh.write("#!/bin/sh\nexit 1\n")         # Claude Code's probe and codex's catalog: not to be had
            os.chmod(os.path.join(self.bin, name), 0o755)
        env = mock.patch.dict(os.environ, {"PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
                                           "CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "claude")})
        env.start()
        self.addCleanup(env.stop)
        for name in ("ANTHROPIC_BASE_URL", "GOOGLE_GEMINI_BASE_URL", "OPENAI_BASE_URL", "CODEX_OSS_BASE_URL"):
            os.environ.pop(name, None)                     # each harness's API its own default's

    def test_before_the_rewrite_every_command_is_refused_naming_each_key_and_its_file(self):
        said = launching.config_problems(config.home())           # as the agent layer's daemon says them as it starts
        self.assertEqual([p.split("]")[0].rsplit(".", 1)[1] for p in said],
                         ["codex", "pi", "opencode", "claude", "antigravity"])
        self.assertTrue(all("which does not exist" in p for p in said), said)
        for argv in (["--dry-run", "claude"], ["config"], ["actors"]):
            code, out, err = self.run_ag(*argv)
            self.assertEqual((code, out), (1, ""), argv)
            self.assertIn("[harnesses.codex] launcher = 'ag.integrations.harnesses.codex.setup.launch:CodexLauncher' "
                          "names " + os.path.join(launching.REPO, "ag", "integrations", "harnesses", "codex", "setup",
                                                  "launch.py") + ", which does not exist", err)

    def test_after_it_every_harness_starts_as_before(self):
        with open(config.path(), "w") as fh:
            fh.write(rewritten(self.before))
        self.assertEqual(launching.config_problems(config.home()), [])
        with open(config.path()) as fh:
            text = fh.read()
        self.assertNotRegex(text, r"(?m)^(launcher|adaptor)\s*=")
        self.assertIn('command = ["agy", "--model", "gemini-4-argon-high", "--dangerously-skip-permissions"]', text)
        commands = {"claude": ["claude"], "codex": ["codex"], "pi": ["pi"], "opencode": ["opencode"],
                    "antigravity": ["agy", "--model", "gemini-4-argon-high", "--dangerously-skip-permissions"]}
        for name, command in commands.items():                         # as `ag <harness>` would run it
            code, out, err = self.run_ag("--dry-run", name)
            self.assertEqual(code, 0, f"{name}: {err}")
            self.assertIn(" ".join(command), out, name)
        started = []

        def start(servers, hook, upstream, port, log_dir="", options=None, **k):   # its hook server: not a real one
            started.append((hook, upstream, port, (options or {}).get("adaptor")))
            return type("Server", (), {"url": f"http://127.0.0.1:{port}"})()
        with mock.patch.object(HookServers, "start", start), mock.patch.object(HookServers, "running", lambda s: []):
            for name, command in commands.items():                     # and launched for real: the runtime's way too
                run = Run([], [], dict(os.environ), "default", self.tmp, pid=os.getpid())
                out = launching.launch(name, run, config.home())
                self.assertEqual(out.argv[:len(command)], command, name)
                if not harnesses.get(name).hook:                       # its adaptor loaded inside it, as named
                    self.assertEqual(out.env["LIGHTHOUSE_ADAPTOR"], launching.resolve_adaptor(harnesses.get(name).adaptor), name)
        self.assertEqual(started, [(harnesses.get(h).hook, upstream, port, harnesses.get(h).adaptor)    # in its hook
                                   for h, upstream, port in (("claude", "https://api.anthropic.com", 4113),
                                                             ("codex", "https://api.openai.com", 4013),
                                                             ("antigravity", "https://generativelanguage.googleapis.com",
                                                              4213))])


class CodexSdk(Home):
    def test_a_codex_model_without_the_sdk_is_refused_before_anything_runs(self):
        # A dependency now, but a Python installed before it was may still lack it (`lighthouse update` reinstalls
        # with --no-deps): the SDK hidden here, as there.
        import importlib.util
        find_spec = importlib.util.find_spec
        hidden = lambda name, *a, **kw: None if name == "openai_codex" else find_spec(name, *a, **kw)  # noqa: E731
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_LLM_MODEL": "codex/gpt-6-sol"}), \
                mock.patch.object(importlib.util, "find_spec", side_effect=hidden):
            code, out, err = self.run_ag("--dry-run", "pi")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("pip install openai-codex", err)


class OwnServerTest(unittest.TestCase):
    """`ag stop` tells the server the session it runs in calls its model through (main.py's `calling_through`)."""

    URLS = ["http://127.0.0.1:4118", "http://127.0.0.1:4014"]

    def test_named_in_its_environment_or_on_the_command_line_of_a_process_it_runs_under(self):
        claude = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:4118/h/g/r/9/l/967000"}
        self.assertEqual(main.calling_through(self.URLS, claude, ["ag stop", "zsh"]), [self.URLS[0]])
        codex = ['codex -c openai_base_url="http://127.0.0.1:4014/h/g/r/9" resume t', "zsh"]
        self.assertEqual(main.calling_through(self.URLS, {}, ["ag stop", "zsh", *codex]), [self.URLS[1]])
        self.assertEqual(main.calling_through(self.URLS, {"X": "http://127.0.0.1:41180/h"}, ["ag stop"]), [])  # another
        self.assertEqual(main.calling_through(self.URLS, {}, ["ag stop", "zsh", "login"]), [])     # a plain terminal

    def test_the_command_lines_of_the_processes_it_runs_under(self):
        url = "http://127.0.0.1:4999"
        script = "from lighthouse.cli import main; print(main.calling_through([%r], {}))" % url
        repo = os.path.dirname(os.path.dirname(os.path.abspath(main.__file__)))
        got = subprocess.run(["sh", "-c", f'"{sys.executable}" -c "{script}"; :', "sh", f"openai_base_url={url}/h/g"],
                             capture_output=True, text=True, env={**os.environ, "PYTHONPATH": os.path.dirname(repo)},
                             timeout=60)
        self.assertEqual(got.stdout.strip(), str([url]), got.stderr)     # the shell it runs under names it


class Reference(unittest.TestCase):
    """The data the docs and `ag --help` are made from says what the code does."""

    def test_the_parser_takes_exactly_the_listed_options(self):
        from lighthouse.cli import usage
        listed = {word for option, _ in usage.OPTIONS for word in option.replace(",", " ").split()
                  if word.startswith("-")}
        source = open(main.__file__, encoding="utf-8").read()
        parsed = set(re.findall(r'"(--?[a-z][a-z-]*)"', source.split("def parse(")[1].split("\ndef ")[0]))
        self.assertEqual(parsed, listed)

    def test_every_command_is_listed(self):
        from lighthouse.cli import usage
        text = " ".join(c for c, _ in usage.COMMANDS) + " " + " ".join(o for o, _ in usage.OPTIONS)
        for command in config.RESERVED:         # (`lighthouse config groups` the home's `gatherers`; `tasks`, `ls`'s old name;
            # `actors`, `agents`'s name before "Agent, not actor")
            self.assertIn({"help": "--help", "gatherers": "groups", "tasks": "ls", "actors": "agents"}.get(command, command),
                          text, command)

    def test_every_environment_variable_read_is_listed(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(main.__file__)))
        # (the app SDK's and the test harness's, lighthouse/sdk and lighthouse/testing since step 15.12b, are the
        # application's own: an app's process and a test's read them, not the command)
        apart = (os.path.join(root, "sdk"), os.path.join(root, "testing"))
        read = set()
        for dirpath, _, names in [*os.walk(root), *os.walk(os.path.dirname(harnesses.__file__))]:
            if any(dirpath == a or dirpath.startswith(a + os.sep) for a in apart):
                continue
            for name in names:
                if name.endswith((".py", ".ts")):
                    text = open(os.path.join(dirpath, name), encoding="utf-8").read()
                    read |= set(re.findall(r"(?:environ(?:\.get)?\(?\[?|process\.env\.|process\.env\[)\s*[\"']?(LIGHTHOUSE_[A-Z_]+)", text))
                    read |= set(re.findall(r'^[A-Z_]*ENV\s*=\s*"(LIGHTHOUSE_[A-Z_]+)"', text, re.M))
        listed = {name for name, *_ in config.ENVIRONMENT}
        listed |= {name for h in harnesses.HARNESSES.values() for name, *_ in h.environment}
        self.assertEqual(read - listed, set())

    def test_every_llm_setting_is_listed(self):
        from lighthouse.agents.context.building import LLM_KEYS, LLM_SETTINGS
        from lighthouse.agents.context.models.cli_client import CLIClient
        import inspect
        listed = {k for k, *_ in LLM_SETTINGS}
        commands = {p for p in inspect.signature(CLIClient).parameters if p.endswith("_command")}
        self.assertEqual((set(LLM_KEYS) | commands) - {"url", "file", "module"}, listed)

if __name__ == "__main__":
    unittest.main()
