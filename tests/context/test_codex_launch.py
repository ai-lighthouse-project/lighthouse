"""codex's launcher (lighthouse/agents/execution/harnesses/codex/launcher.py): the provider codex would use and where
it relays, what codex is started with -- and nothing codex reads written --
and the hook servers it starts."""

import json
import os
import unittest
from unittest import mock

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses.codex import launcher as codex
from lighthouse.agents.execution.model_calls.relays import HookServers, _listening, config_part
from lighthouse.agents.execution.harnesses.launching import LaunchError
from cli_home import Home


GEMINI = '''model_provider = "gemini"
[model_providers.gemini]
base_url = "http://127.0.0.1:4011/v1"
env_key = "LITELLM_KEY"
wire_api = "responses"
[model_providers.azure]
base_url = "https://example.azure.com/openai/v1"
'''
WORK = 'model_provider = "azure"\n'               # $CODEX_HOME/work.config.toml: the profile `-p work` lays over it

NO_COMPACTION = ["-c", "model_auto_compact_token_limit=1000000000000000"]     # codex's own compaction off


class Plan(Home):
    def codex_config(self, text: str) -> str:
        path = os.path.join(self.codex_home, "config.toml")
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def profile(self, name: str, text: str) -> str:
        """$CODEX_HOME/<name>.config.toml, the file `-p <name>` lays over config.toml (codex 0.169.1, 0.174.0)."""
        path = os.path.join(self.codex_home, name + ".config.toml")
        with open(path, "w") as fh:
            fh.write(text)
        return path


    def test_the_provider_codex_would_use(self):
        self.codex_config(GEMINI)
        p = codex.plan(["exec", "hi"], {}, dict(os.environ))
        self.assertEqual((p.provider, p.upstream, p.path), ("gemini", "http://127.0.0.1:4011", "/v1"))
        self.assertEqual(p.argv(["codex"], "http://127.0.0.1:4013", "demo"),
                         ["codex", *NO_COMPACTION, "-c",
                          'model_providers.gemini.base_url="http://127.0.0.1:4013/h/demo/v1"', "exec", "hi"])
        self.assertEqual(p.base_url("http://127.0.0.1:4013", None), "http://127.0.0.1:4013/v1")

    def test_arguments_and_profiles_choose_it(self):
        self.codex_config(GEMINI)
        env = dict(os.environ)
        self.assertEqual(codex.plan(["-c", "model_provider=azure"], {}, env).provider, "azure")
        self.assertEqual(codex.plan(["--config=model_provider=\"azure\""], {}, env).provider, "azure")
        self.profile("work", WORK)
        work = codex.plan(["-p", "work", "exec"], {}, env)
        self.assertEqual((work.provider, work.upstream, work.path),
                         ("azure", "https://example.azure.com", "/openai/v1"))
        self.assertEqual(codex.plan(["--profile=work"], {}, env).provider, "azure")
        self.assertEqual(codex.plan([], {}, env).provider, "gemini", "the profile only where -p names it")
        self.assertEqual(codex.plan(["-p", "none-such"], {}, env).provider, "gemini", "no file: nothing laid over")
        self.assertEqual(codex.plan([], {"provider": "azure"}, env).provider, "azure")    # [harnesses.codex]'s

    def test_a_profile_is_laid_over_config_toml_as_codex_lays_it(self):
        self.codex_config('model = "gpt-a"\nmodel_context_window = 200000\n' + GEMINI)
        self.profile("work", 'model = "gpt-b"\n[model_providers.gemini]\nbase_url = "http://127.0.0.1:4022/v2"\n')
        p = codex.plan(["-p", "work"], {}, dict(os.environ))
        self.assertEqual((p.provider, p.upstream, p.path), ("gemini", "http://127.0.0.1:4022", "/v2"))
        self.assertEqual((p.model, p.window), ("gpt-b", 200000), "a table key by key, the rest replaced")

    def test_a_profile_in_its_command_is_read_and_no_second_one_is_given(self):
        # ([harnesses.codex] command = ["codex", "-p", "work"]: codex takes one -p -- "the argument '--profile' cannot
        # be used multiple times" -- so its MCP servers stay -c there)
        from lighthouse.agents.execution.harnesses.launching import Run
        self.codex_config(GEMINI)
        self.profile("work", WORK)
        self.assertEqual(codex.plan([], {}, dict(os.environ), ["-p", "work"]).provider, "azure")
        h = harnesses.get("codex")

        class Servers(HookServers):
            def start(self, *a, **k):
                return type("Server", (), {"url": "http://127.0.0.1:4013"})()

            def running(self):
                return []
        asked = []
        with mock.patch.object(codex, "HookServers", Servers), \
                mock.patch.object(codex, "catalog", side_effect=lambda c, e: asked.append(c) or {}):
            got = codex.launch(h, Run(["-c", 'mcp_servers.a.url="http://x/"', "-m", "gpt-x"], ["codex", "-p", "work"],
                                      dict(os.environ), "demo", "/w", pid=4321), dict(h.defaults), self.home)
        self.assertEqual(asked, [["codex"]], "its catalog asked without the profile (`codex debug models` takes none)")
        self.assertEqual(codex.without_profile(["codex", "-c", "x=1", "--profile=w", "-p", "v", "--no-daemon"]),
                         ["codex", "-c", "x=1", "--no-daemon"])
        self.assertEqual(got.argv.count("-p"), 1)
        self.assertIn('mcp_servers.a.url="http://x/"', got.argv)
        self.assertFalse(os.path.exists(os.path.join(self.codex_home, "lighthouse-4321.config.toml")))

    def test_a_legacy_profile_is_refused_in_codex_s_words(self):
        env = dict(os.environ)
        self.codex_config('profile = "work"\n' + GEMINI)
        with self.assertRaises(LaunchError) as said:
            codex.plan([], {}, env)
        self.assertIn('legacy `profile = "work"` config is no longer supported; use `--profile work` with '
                      '`work.config.toml` instead', str(said.exception))
        self.codex_config(GEMINI)
        with self.assertRaises(LaunchError):
            codex.plan(["-c", 'profile="work"'], {}, env)                       # given as a -c, the same
        self.codex_config(GEMINI + '[profiles.work]\nmodel_provider = "azure"\n')
        self.assertEqual(codex.plan([], {}, env).provider, "gemini", "a [profiles.x] table alone: not read, not refused")
        with self.assertRaises(LaunchError) as said:
            codex.plan(["-p", "work"], {}, env)
        self.assertIn("--profile `work` cannot be used while", str(said.exception))
        with self.assertRaises(LaunchError) as said:
            codex.plan(["-p", "../work"], {}, env)
        self.assertIn("invalid --profile value", str(said.exception))

    def test_a_base_url_in_the_arguments_is_where_it_relays_and_is_taken_out(self):
        self.codex_config(GEMINI)
        p = codex.plan(["-c", 'model_providers.gemini.base_url="http://10.0.0.1:9/api"', "exec", "x"], {},
                       dict(os.environ))
        self.assertEqual((p.upstream, p.path, p.args), ("http://10.0.0.1:9", "/api", ["exec", "x"]))

    def test_codex_s_built_in_openai_by_its_openai_base_url(self):
        self.codex_config('model = "gpt"\n')
        env = dict(os.environ)
        p = codex.plan(["exec", "hi"], {}, env)                                       # an API key: the API
        self.assertEqual((p.provider, p.upstream, p.path), ("openai", "https://api.openai.com", "/v1"))
        self.assertEqual(p.argv(["codex"], "http://127.0.0.1:4013", "demo"),
                         ["codex", *NO_COMPACTION, "-c", 'openai_base_url="http://127.0.0.1:4013/h/demo/v1"',
                          "exec", "hi"])
        with open(os.path.join(self.codex_home, "auth.json"), "w") as fh:            # a ChatGPT login
            json.dump({"auth_mode": "chatgpt", "tokens": {"access_token": "t"}}, fh)
        p = codex.plan([], {}, env)
        self.assertEqual((p.upstream, p.path), ("https://chatgpt.com", "/backend-api/codex"))
        self.codex_config('openai_base_url = "http://10.0.0.1:9/v1"\n')             # config.toml's
        self.assertEqual(codex.plan([], {}, env).upstream, "http://10.0.0.1:9")
        p = codex.plan(["-c", 'openai_base_url="http://10.0.0.2:9/api"', "exec"], {}, env)   # the arguments'
        self.assertEqual((p.upstream, p.path, p.args), ("http://10.0.0.2:9", "/api", ["exec"]))

    def test_codex_s_local_providers_by_its_environment(self):
        self.codex_config('model = "gpt-oss:20b"\n')
        env = {k: v for k, v in os.environ.items() if not k.startswith("CODEX_OSS_")}
        p = codex.plan(["-c", "model_provider=ollama", "exec", "hi"], {}, env)
        self.assertEqual((p.provider, p.upstream, p.path), ("ollama", "http://localhost:11434", "/v1"))
        self.assertEqual(p.argv(["codex"], "http://127.0.0.1:4013", "demo"),
                         ["codex", *NO_COMPACTION, "-c", "model_provider=ollama", "exec", "hi"])   # not a -c: the env
        self.assertEqual(p.env({"A": "1"}, "http://127.0.0.1:4013", "demo"),
                         {"A": "1", "CODEX_OSS_BASE_URL": "http://127.0.0.1:4013/h/demo/v1"})
        self.assertEqual(codex.plan(["--oss", "--local-provider=lmstudio"], {}, env).upstream,
                         "http://localhost:1234")
        self.codex_config('oss_provider = "ollama"\n')
        self.assertEqual(codex.plan(["--oss"], {}, {**env, "CODEX_OSS_PORT": "9"}).upstream, "http://localhost:9")
        self.assertEqual(codex.plan(["--oss"], {}, {**env, "CODEX_OSS_BASE_URL": "http://10.0.0.1:5/v1"}).upstream,
                         "http://10.0.0.1:5")

    def test_what_it_cannot_hook(self):
        self.codex_config('model = "gpt"\n')
        env = dict(os.environ)
        with self.assertRaisesRegex(LaunchError, "signs each request"):
            codex.plan(["-c", "model_provider=amazon-bedrock"], {}, env)
        with self.assertRaisesRegex(LaunchError, "not defined"):
            codex.plan(["-c", "model_provider=nowhere"], {}, env)
        with self.assertRaisesRegex(LaunchError, "--local-provider"):
            codex.plan(["--oss"], {}, env)                                            # oss_provider unset

    def test_codex_s_own_compaction_is_off_for_the_run(self):
        self.codex_config(GEMINI)
        p = codex.plan(["exec", "hi"], {}, dict(os.environ))
        self.assertTrue(p.compaction_off)
        self.assertEqual(p.argv(["codex"], "http://127.0.0.1:4013", None)[1:3], NO_COMPACTION)

    def test_a_compaction_limit_of_the_user_s_own_stays(self):
        env = dict(os.environ)
        self.codex_config(GEMINI)
        given = codex.plan(["-c", "model_auto_compact_token_limit=50000", "exec"], {}, env)        # the arguments'
        self.profile("work", WORK + "model_auto_compact_token_limit = 40000\n")
        profile = codex.plan(["-p", "work"], {}, env)                                              # the profile's
        self.codex_config("model_auto_compact_token_limit = 30000\n" + GEMINI)
        configured = codex.plan([], {}, env)                                                      # config.toml's
        for p, limit in ((given, 50000), (profile, 40000), (configured, 30000)):
            self.assertFalse(p.compaction_off)
            self.assertNotIn(NO_COMPACTION[1], p.argv(["codex"], "http://127.0.0.1:4013", None))
            self.assertTrue(any(f"model_auto_compact_token_limit={limit}" in n for n in p.notes), p.notes)
        self.assertIn("model_auto_compact_token_limit=50000", given.argv(["codex"], "http://127.0.0.1:4013", None))

    def test_other_wire_apis_are_noted(self):
        self.codex_config('model_provider = "c"\n[model_providers.c]\nbase_url = "http://h/v1"\nwire_api = "chat"\n')
        self.assertIn("wire_api", codex.plan([], {}, dict(os.environ)).notes[0])

    def test_the_thread_a_resume_opens_is_known_so_ag_claims_it(self):
        self.codex_config(GEMINI)
        env, thread = dict(os.environ), "01a174b3-97cf-7663-9a49-842b19cf2a67"
        for args in (["resume", thread], ["-m", "m", "--no-alt-screen", "resume", thread],
                     ["exec", "--json", "-m", "resume", "resume", thread, "-"]):         # a model named "resume"
            self.assertEqual(codex.plan(args, {}, env).session, thread, args)
        for args in ([], ["exec", "hi"], ["resume"], ["resume", "--last"], ["exec", "resume", "--last", "-"],
                     ["-m", "resume", thread]):                                          # new, or not said which
            self.assertIsNone(codex.plan(args, {}, env).session, args)

    def test_a_run_names_itself_in_the_url_and_a_dry_run_does_not(self):
        from unittest import mock
        from lighthouse.agents.execution.harnesses.launching import Run
        self.codex_config(GEMINI)
        h = harnesses.get("codex")

        class Servers(HookServers):
            def start(self, *a, **k):
                return type("Server", (), {"url": "http://127.0.0.1:4013"})()

            def running(self):
                return []
        run = lambda dry: Run(["exec", "hi"], ["codex"], dict(os.environ), "demo", "/w", dry_run=dry,
                              pid=None if dry else 4321)
        url = 'model_providers.gemini.base_url="http://127.0.0.1:4013/h/demo{}' + config_part(self.codex_home) + '/l/244800/v1"'
        with mock.patch.object(codex, "HookServers", Servers):
            launched = lambda r: codex.launch(h, r, dict(h.defaults), self.home)
            self.assertIn(url.format("/r/4321"), launched(run(False)).argv)    # the process codex runs as (`Run.pid`);
            self.assertIn(url.format(""), launched(run(True)).argv)             # its home, where its rollouts are
            mine = Run(["exec", "hi"], ["codex"], dict(os.environ), "demo", "/w", channel="dash-1", pid=4321)
            self.assertIn(url.format("/r/4321/a/dash-1"), launched(mine).argv)  # its thread's channel, chosen

    def test_codex_runs_without_its_background_server_where_it_can(self):
        self.codex_config(GEMINI)
        env = dict(os.environ)
        for args, given, first in (([], True, "--no-daemon"), (["exec", "hi"], True, "--no-daemon"),
                                   (["--no-daemon", "resume", "t"], True, "-c"),       # said already: not twice
                                   (["exec", "hi"], False, "-c")):                   # a codex without it
            p = codex.plan(args, {}, env)
            p.daemonless = given
            argv = p.argv(["codex"], "http://127.0.0.1:4013", "demo")
            self.assertEqual((argv[1], argv.count("--no-daemon")), (first, int(given or "--no-daemon" in args)), args)
        fake = os.path.join(self.tmp, "fake-codex")
        for helps, expect in (("  --no-daemon  Run without the shared background server", True), ("  --no-daemonize", False)):
            with open(fake, "w") as fh:
                fh.write(f"#!/bin/sh\necho '{helps}'\n")
            os.chmod(fake, 0o755)
            self.assertEqual(codex.takes([fake], env, "--no-daemon"), expect)
        self.assertFalse(codex.takes([os.path.join(self.tmp, "none")], env, "--no-daemon"))

    def test_dry_run_writes_nothing_codex_reads(self):
        path = self.codex_config(GEMINI)
        before = self.read(path)
        code, out, err = self.run_ag("--dry-run", "--group", "demo", "codex", "exec", "hi")
        self.assertEqual(code, 0, err)
        self.assertIn(f'model_providers.gemini.base_url="http://127.0.0.1:4013/h/demo{config_part(self.codex_home)}/l/244800/v1"', out)
        self.assertIn("model_auto_compact_token_limit=1000000000000000", out)
        self.assertNotIn("LIGHTHOUSE_GROUP", out)                                              # the URL carries it
        self.assertEqual(self.read(path), before)
        self.assertEqual(os.listdir(self.codex_home), ["config.toml"])
        with open(os.path.join(self.home, "config.toml")) as fh:                       # ag's own, in its home
            text = fh.read()
        self.assertIn("[harnesses.codex]", text)
        self.assertIn("[context]", text)                                       # beside the context's settings


SERVERS = ["-c", 'mcp_servers.ag-apps.url="http://127.0.0.1:4200/mcp/a1"', "-c", "mcp_servers.ag-apps.tool_timeout_sec=900",
           "-c", 'mcp_servers.ag-apps.bearer_token_env_var="LIGHTHOUSE_RUN_TOKEN"',
           "-c", 'mcp_servers.ag-apps.tools.actors_list.approval_mode="approve"']


def dead_pid() -> int:
    """A pid no process has now: one that has just ended."""
    import subprocess
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


class ServersFile(Home):
    """Its MCP servers in a file (`servers_file`): codex's title and recap threads replace the `mcp_servers` table its
    `-c` overrides build with one of `{enabled = false}`, which leaves a server given by `-c` alone with no url (codex
    0.169.1 and 0.174.0: "invalid transport", no title, no recap); one in a file layer keeps it."""

    def file(self, name):
        return os.path.join(self.codex_home, name + ".config.toml")

    def test_its_servers_move_to_a_file_given_as_its_profile(self):
        import stat
        import tomllib
        args = [*SERVERS, "-m", "gpt-x", "--config=mcp_servers.other.url=\"http://127.0.0.1:4200/mcp/a1/o\"",
                "-c", 'developer_instructions="hi"', "resume", "019a0000-0000-7000-8000-000000000000"]
        out, profile, notes = codex.servers_file(args, self.codex_home, os.getpid())
        self.assertEqual(profile, f"lighthouse-{os.getpid()}")
        self.assertEqual(out, ["-m", "gpt-x", "-c", 'developer_instructions="hi"', "resume",
                               "019a0000-0000-7000-8000-000000000000"])
        path = self.file(profile)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path, "rb") as fh:
            got = tomllib.load(fh)
        self.assertEqual(got, {"mcp_servers": {
            "ag-apps": {"url": "http://127.0.0.1:4200/mcp/a1", "tool_timeout_sec": 900,
                        "bearer_token_env_var": "LIGHTHOUSE_RUN_TOKEN",
                        "tools": {"actors_list": {"approval_mode": "approve"}}},
            "other": {"url": "http://127.0.0.1:4200/mcp/a1/o"}}})
        self.assertTrue(codex._as_written(path))
        self.assertTrue(any(path in n and f"-p {profile}" in n for n in notes), notes)
        self.assertEqual([n for n in os.listdir(self.codex_home)], [profile + ".config.toml"], "nothing else written")

    def test_a_later_override_wins_as_with_c(self):
        out, profile, _ = codex.servers_file(["-c", 'mcp_servers.a.url="http://x/1"', "-c",
                                              'mcp_servers.a={url="http://x/2", env_http_headers={X="Y"}}',
                                              "-c", "mcp_servers.a.tool_timeout_sec=5"], self.codex_home, os.getpid())
        import tomllib
        with open(self.file(profile), "rb") as fh:
            self.assertEqual(tomllib.load(fh), {"mcp_servers": {"a": {"url": "http://x/2", "env_http_headers": {"X": "Y"},
                                                                      "tool_timeout_sec": 5}}})

    def test_any_string_is_said_back_as_it_was(self):
        import tomllib
        tricky = 'a "quoted" \\ back\\slash, a tab\t, é, 🐦'
        _, profile, _ = codex.servers_file(["-c", "mcp_servers.x-y.url=" + json.dumps(tricky, ensure_ascii=False),
                                            "-c", 'mcp_servers.x-y.args=["a", 1, true]'], self.codex_home, os.getpid())
        with open(self.file(profile), "rb") as fh:
            got = tomllib.load(fh)["mcp_servers"]["x-y"]
        self.assertEqual((got["url"], got["args"]), (tricky, ["a", 1, True]))
        _, profile, _ = codex.servers_file(["-c", "mcp_servers.z.url=not toml \\u{d83d}"], self.codex_home, os.getpid())
        with open(self.file(profile), "rb") as fh:                # (not TOML: the string itself, as codex takes it)
            self.assertEqual(tomllib.load(fh)["mcp_servers"]["z"]["url"], "not toml \\u{d83d}")

    def test_kept_as_c_where_it_cannot_be_a_file(self):
        pid = os.getpid()
        for args, dry, given_pid, why in (
                ([*SERVERS], True, pid, "a dry run"),
                ([*SERVERS], False, None, "no process of its own"),
                ([*SERVERS, "app-server"], False, pid, "app-server takes no -p"),
                ([*SERVERS, "-p", "work"], False, pid, "a profile of its own"),
                ([*SERVERS, "--profile=work"], False, pid, "a profile of its own"),
                (["-c", 'mcp_servers.a.url="http://x/mcp?run_token=s3cret"'], False, pid, "a token in a url")):
            out, profile, notes = codex.servers_file(args, self.codex_home, given_pid, dry)
            self.assertEqual((out, profile), (args, None), why)
            self.assertEqual(os.listdir(self.codex_home), [], why)
        out, profile, notes = codex.servers_file(["-c", 'model="x"'], self.codex_home, pid)
        self.assertEqual((out, profile, os.listdir(self.codex_home)), (["-c", 'model="x"'], None, []), "no servers")
        self.assertFalse(any("s3cret" in n for n in notes))

    def test_files_of_ended_runs_pruned_one_codex_saved_to_kept_and_said(self):
        mine, gone, edited, alive = os.getpid(), dead_pid(), dead_pid(), os.getppid()
        for pid in (gone, edited, alive):
            codex.servers_file([*SERVERS], self.codex_home, pid)
        with open(self.file(f"lighthouse-{edited}"), "a") as fh:     # codex saved its reader's theme to it (-p's file)
            fh.write('[tui]\ntheme = "dracula"\n')
        others = ["config.toml", "work.config.toml", "lighthouse-x.config.toml", f"lighthouse-{gone}.config.toml.bak"]
        for name in others:
            with open(os.path.join(self.codex_home, name), "w") as fh:
                fh.write("")
        _, profile, notes = codex.servers_file([*SERVERS], self.codex_home, mine)
        left = sorted(os.listdir(self.codex_home))
        self.assertNotIn(f"lighthouse-{gone}.config.toml", left, "an ended run's, as written: removed")
        self.assertIn(f"lighthouse-{edited}.config.toml", left, "one codex saved settings to: kept")
        self.assertIn(f"lighthouse-{alive}.config.toml", left, "a run still going: kept")
        self.assertIn(f"lighthouse-{mine}.config.toml", left)
        for name in others:
            self.assertIn(name, left, "only lighthouse-<pid>.config.toml files are ever pruned")
        said = [n for n in notes if "codex saved settings" in n]
        self.assertEqual(len(said), 1)
        self.assertIn(self.file(f"lighthouse-{edited}"), said[0])
        self.assertIn(os.path.join(self.codex_home, "config.toml"), said[0])

    def profile(self, pid, extra=""):
        """Run `pid`'s profile in the codex home as `servers_file` writes it (made in a folder of its own, so no prune
        runs here), with `extra` after it, as codex adds to it."""
        import tempfile
        with tempfile.TemporaryDirectory() as other:
            codex.servers_file([*SERVERS], other, os.getpid())
            with open(os.path.join(other, f"lighthouse-{os.getpid()}.config.toml")) as fh:
                text = fh.read()
        with open(self.file(f"lighthouse-{pid}"), "w") as fh:
            fh.write(text + extra)

    def test_codex_s_own_new_model_counter_is_no_saved_setting(self):
        """codex 0.174.0 writes `[tui] model_availability_nux` into every run's profile (how often it showed its
        new-model notice): that alone kept every file of an ended run. Now such a file is removed; one with a setting of
        its reader's beside it (/model's choice) is still kept, and said."""
        counted, chosen = dead_pid(), dead_pid()
        self.profile(counted, '\n[tui.model_availability_nux]\n"gpt-6.1-sol" = 3\n')
        self.profile(chosen, 'model = "gpt-6.2-sol"\n\n[tui.model_availability_nux]\n"gpt-6.1-sol" = 1\n')
        notes = codex.prune(self.codex_home)
        left = os.listdir(self.codex_home)
        self.assertNotIn(f"lighthouse-{counted}.config.toml", left)
        self.assertIn(f"lighthouse-{chosen}.config.toml", left)
        self.assertEqual(len(notes), 1)
        self.assertIn(f"lighthouse-{chosen}", notes[0])

    def test_the_agent_service_s_start_sweeps_ended_runs_profiles_and_nothing_else(self):
        """`sweep`, as the agent service starts: CODEX_HOME's ended runs' profiles removed (as written, or with codex's
        own counter alone); a run still going keeps its own; one with saved settings kept; nothing else touched."""
        gone, counted, chosen, alive = dead_pid(), dead_pid(), dead_pid(), os.getppid()
        self.profile(gone)
        self.profile(counted, '\n[tui.model_availability_nux]\n"gpt-6.1-sol" = 4\n')
        self.profile(chosen, 'model_reasoning_effort = "high"\n')
        self.profile(alive)
        others = {"config.toml": 'model = "x"\n', "auth.json": "{}", "work.config.toml": "",
                  f"lighthouse-{gone}.config.toml.bak": ""}
        for name, text in others.items():
            with open(os.path.join(self.codex_home, name), "w") as fh:
                fh.write(text)
        removed, kept = codex.sweep({"CODEX_HOME": self.codex_home})
        left = sorted(os.listdir(self.codex_home))
        self.assertEqual(removed, 2)
        self.assertEqual(left, sorted([*others, f"lighthouse-{chosen}.config.toml", f"lighthouse-{alive}.config.toml"]))
        self.assertEqual(len(kept), 1)
        for name, text in others.items():
            with open(os.path.join(self.codex_home, name)) as fh:
                self.assertEqual(fh.read(), text, name)
        self.assertEqual(codex.sweep({"CODEX_HOME": os.path.join(self.codex_home, "none")}), (0, []))

    def test_the_agent_service_sweeps_as_it_starts_unless_the_stub_stands_in(self):
        """runtime/launch.py's `upkeep` (the agent service's start) runs codex's `at_service_start` -- its sweep -- and
        says what it did; nothing where the stub stands in for every harness."""
        from unittest import mock
        from lighthouse.agents.execution.harnesses import stub
        from lighthouse.agents.execution.runtime import launch
        for stubbed, said in ((False, ["codex's per-run profiles: 3 of ended runs removed; 1 kept, holding settings "
                                       "codex saved"]), (True, [])):
            with mock.patch.object(stub, "on", return_value=stubbed), \
                    mock.patch.object(codex, "sweep", return_value=(3, ["kept one"])) as swept:
                self.assertEqual(launch.upkeep(), said, f"stub on: {stubbed}")
                self.assertEqual(swept.called, not stubbed)

    def test_a_file_of_its_pid_codex_saved_to_is_kept(self):
        pid = os.getpid()
        codex.servers_file([*SERVERS], self.codex_home, pid)
        with open(self.file(f"lighthouse-{pid}"), "a") as fh:
            fh.write('model = "gpt-y"\n')
        before = self.read(self.file(f"lighthouse-{pid}"))
        out, profile, notes = codex.servers_file([*SERVERS], self.codex_home, pid)    # (its pid an earlier run's)
        self.assertEqual((out, profile), (SERVERS, None))
        self.assertEqual(self.read(self.file(f"lighthouse-{pid}")), before)
        self.assertTrue(any("holds settings codex saved" in n for n in notes), notes)

    def test_launch_gives_the_profile_and_no_servers_as_c(self):
        from lighthouse.agents.execution.harnesses.launching import Run
        self.codex_config(GEMINI)
        h = harnesses.get("codex")

        class Servers(HookServers):
            def start(self, *a, **k):
                return type("Server", (), {"url": "http://127.0.0.1:4013"})()

            def running(self):
                return []
        with mock.patch.object(codex, "HookServers", Servers):
            got = codex.launch(h, Run([*SERVERS, "resume", "t"], ["codex"], dict(os.environ), "demo", "/w", pid=4321),
                               dict(h.defaults), self.home)
        self.assertEqual(got.argv[got.argv.index("-p") + 1], "lighthouse-4321")
        self.assertLess(got.argv.index("-p"), got.argv.index("resume"), "before its subcommand")
        self.assertFalse([a for a in got.argv if a.startswith("mcp_servers")])
        self.assertTrue(os.path.exists(self.file("lighthouse-4321")))
        self.assertTrue(any("lighthouse-4321.config.toml" in n for n in got.notes))

    def codex_config(self, text: str) -> str:
        path = os.path.join(self.codex_home, "config.toml")
        with open(path, "w") as fh:
            fh.write(text)
        return path


class Lifecycle(Home):
    def test_one_started_with_another_adaptor_is_not_shared(self):
        port = 46000 + os.getpid() % 1000
        setup, servers = harnesses.get("codex").hook, HookServers(self.home)
        mine = {"adaptor": "lighthouse.agents.execution.harnesses.codex.adaptor:CodexAdaptor"}
        server = servers.start(setup, "http://127.0.0.1:9", port, options=mine)
        self.addCleanup(servers.stop, server)
        self.assertEqual(server.options, mine)
        with open(os.path.join(servers.directory, f"{server.port}.json")) as fh:
            self.assertIn("CodexAdaptor", fh.read())                                  # recorded
        self.assertEqual(servers.find(setup, "http://127.0.0.1:9", "", mine).pid, server.pid)
        self.assertIsNone(servers.find(setup, "http://127.0.0.1:9", "", {"adaptor": "other:Adaptor"}))

    def test_started_once_shared_then_stopped(self):
        port = 47000 + os.getpid() % 1000
        setup, servers = harnesses.get("codex").hook, HookServers(self.home)
        server = servers.start(setup, "http://127.0.0.1:9", port)
        self.addCleanup(servers.stop, server)
        self.assertTrue(_listening(server.port))
        self.assertEqual(servers.start(setup, "http://127.0.0.1:9", port).pid, server.pid)       # shared
        other = servers.start(setup, "http://127.0.0.1:10", port)                               # another upstream
        self.addCleanup(servers.stop, other)
        self.assertNotEqual(other.port, server.port)
        self.assertEqual({s.port for s in servers.running()}, {server.port, other.port})
        self.assertEqual(len(harnesses.get("codex").status({}, self.home)), 2)
        code, out, _ = self.run_ag("stop")
        self.assertEqual(code, 0)
        self.assertEqual(servers.running(), [])

    def test_not_stopped_from_a_session_that_calls_through_it_unless_forced(self):
        port = 48000 + os.getpid() % 1000
        servers = HookServers(self.home)
        server = servers.start(harnesses.get("codex").hook, "http://127.0.0.1:9", port)
        self.addCleanup(servers.stop, server)
        with mock.patch.dict(os.environ, {"OPENAI_BASE_URL": f"{server.url}/h/g/r/1"}):
            code, out, err = self.run_ag("stop")
            self.assertEqual(code, 1)
            self.assertIn(f"calls its model through {server.url}", err)
            self.assertEqual([s.port for s in servers.running()], [server.port])        # still serving it
            code, out, _ = self.run_ag("stop", "--force")
        self.assertEqual(code, 0)
        self.assertIn(f"stopped the hook server :{server.port}", out)
        self.assertEqual(servers.running(), [])
        self.assertEqual(self.run_ag("stop", "--now")[0], 1)                         # no other option

    def test_a_launcher_lists_and_stops_only_its_own_harness_servers(self):
        port = 45000 + os.getpid() % 1000
        servers = HookServers(self.home)
        h = harnesses.get("codex")
        server = servers.start(h.hook, "http://127.0.0.1:9", port)
        self.addCleanup(servers.stop, server)
        # another harness's, recorded in the same directory (this process's pid: alive, and never signalled)
        other = os.path.join(servers.directory, "1.json")
        with open(other, "w", encoding="utf-8") as fh:
            json.dump({"port": 1, "pid": os.getpid(), "upstream": "http://127.0.0.1:11",
                       "hook": harnesses.get("claude").hook}, fh)
        self.addCleanup(lambda: os.path.exists(other) and os.remove(other))
        # and an older ag's (before step 17: the module it ran, `setup`): not read, so neither listed nor stopped
        older = os.path.join(servers.directory, "2.json")
        with open(older, "w", encoding="utf-8") as fh:
            json.dump({"port": 2, "pid": os.getpid(), "upstream": "http://127.0.0.1:9",
                       "setup": "lighthouse.agents.context.calls.harnesses.codex.setup.setup"}, fh)
        self.addCleanup(lambda: os.path.exists(older) and os.remove(older))
        self.assertEqual([line.split()[2] for line in h.status({}, self.home)], [f":{server.port}"])
        self.assertEqual(h.stop({}, self.home), [f"stopped the hook server :{server.port} (-> http://127.0.0.1:9)"])
        self.assertEqual([s.port for s in servers.running()], [1])                     # the other harness's, kept
        self.assertTrue(os.path.exists(older))                                         # the older ag's, untouched

    def test_one_that_fails_to_start_says_why(self):
        with self.assertRaisesRegex(RuntimeError, "did not start"):
            HookServers(self.home).start("no.such.module", "http://127.0.0.1:9", 47999 - os.getpid() % 1000)

if __name__ == "__main__":
    unittest.main()
