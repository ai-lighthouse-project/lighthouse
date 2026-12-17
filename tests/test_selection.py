"""The test selection (tests/selection/, DESIGN.md "Testing"): the map of parts held to the repository -- every test
has parts, every file is a part's, the shared base's, a test's or docs, every Python import across parts declared,
every quarantined test there -- and the selector's rules, on a small repository of its own."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from selection import checks, quarantine  # noqa: E402
from selection.model import Map  # noqa: E402
from selection.plan import Selector  # noqa: E402
from selection.runners import judge, pyrun  # noqa: E402


class MapTest(unittest.TestCase):
    """parts.toml against the repository as it is: each check's findings, said."""

    @classmethod
    def setUpClass(cls):
        cls.m = Map()
        cls.found = checks.problems(cls.m)

    def check(self, name):
        self.assertEqual(self.found[name], [], f"{name} (tests/selection/parts.toml): " + "\n  ".join(self.found[name]))

    def test_every_file_is_a_part_s_the_base_s_a_test_s_or_docs(self):
        self.check("unmapped files")

    def test_every_python_import_across_parts_is_declared(self):
        self.check("undeclared imports")

    def test_every_name_the_map_uses_is_a_part_or_a_group(self):
        self.check("unknown names")

    def test_no_entry_of_the_map_is_stale(self):
        self.check("stale entries")

    def test_every_test_has_parts(self):
        self.check("tests with no part")

    def test_every_test_file_is_run_by_the_plan(self):
        self.check("tests run by nothing")

    def test_every_quarantined_test_is_there(self):
        self.check("quarantine")

    def test_every_test_module_imports_the_suite_s_guard_first(self):
        self.check("unguarded test modules")

    def test_the_python_suite_is_what_unittest_discovers(self):
        """The plan's Python tests are the modules `python -m unittest discover -s .` (from tests/) runs."""
        tests = self.m.tests()
        ours = {t.run.split(".")[0] if t.suite == "python" else t.run for t in tests.values()
                if t.suite in ("python", "context") and t.id != "ctx:ts"}
        here = os.path.dirname(os.path.abspath(__file__))
        found = set()

        def walk(suite):
            for t in suite:
                if isinstance(t, unittest.TestSuite):
                    walk(t)
                else:
                    found.add(type(t).__module__)
        # (names only: modules are not imported -- discovery's own rule, test*.py in packages, read off the tree)
        for folder, dirs, files in os.walk(here):
            rel = os.path.relpath(folder, here)
            if rel != "." and not os.path.isfile(os.path.join(folder, "__init__.py")):
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if not d.startswith((".", "_")) or d == "_suite_home"]
            for name in files:
                if name.startswith("test") and name.endswith(".py"):
                    found.add(((rel + "/") if rel != "." else "").replace("/", ".") + name[:-3])
        self.assertEqual(sorted(found - ours), [])
        self.assertEqual(sorted(ours - found), [])

    def test_the_real_map_selects_by_parts(self):
        s = Selector(self.m)
        docs = s.plan(["README.md", "lighthouse/platform/src/relationships/DESIGN.md"], base="b")
        self.assertEqual(set(docs.selected), set())
        design = s.plan(["DESIGN.md"], base="b")                         # read by a test: that test alone
        self.assertEqual(set(design.selected), {"py:test_agent_api"})
        places = s.plan(["lighthouse/platform/src/relationships/tasks.ts"], base="b")
        specs = [t for t in places.selected if t.startswith("pw:frontend/compositor/")]
        self.assertTrue(specs)
        self.assertLess(len(specs), len(places.every("playwright")))       # main.ts wires it, every test needs not run
        self.assertIn("py:test_platform_conformance.ConformanceTest.test_places", places.selected)
        self.assertNotIn("py:test_platform_conformance.ConformanceTest.test_docs", places.selected)
        self.assertIn("node:@lighthouse/platform", places.selected)
        tokens = s.plan(["frontend/packages/tokens/src/index.ts"], base="b")
        self.assertIn("node:@lighthouse/tokens", tokens.selected)
        self.assertIn("node:@lighthouse/compositor", tokens.selected)        # a workspace dependency of it
        self.assertNotIn("node:@lighthouse/protocol", tokens.selected)
        base = s.plan(["pnpm-lock.yaml"], base="b")
        self.assertEqual(set(base.selected), set(base.tests))

    def test_policy_reads_select_the_context_server_integration(self):
        selector = Selector(self.m)
        for module in ("assembly", "parallel"):
            with self.subTest(module=module):
                path = f"lighthouse/agents/context/policies/proactive_context_manager/read/{module}.py"
                plan = selector.plan([path], base="b")
                self.assertFalse(plan.everything)
                self.assertIn("ctx:test_server", plan.selected)
                self.assertIn("py:test_types", plan.selected)


def _write(root, files):
    for path, text in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(textwrap.dedent(text))


#: A repository of its own: two Python parts (core <- svc), a contract between svc and a TypeScript part (web), a
#: composition root (main) wiring web and docs, a black-box browser test tagged, a test helper, docs -- and an app's
#: browser tests (app/e2e: the app-e2e suite, as Notepad's), tagged with web.
REPO = {
    "tests/selection/parts.toml": """
        [base]
        everything = ["pyproject.toml", "tests/selection/"]
        [base.suites]
        playwright = ["e2e/test.ts"]
        app-e2e = ["app/playwright.config.ts"]
        [docs]
        paths = ["*.md", "**/*.md"]
        [groups]
        page = ["web", "main"]
        [parts.core]
        paths = ["pkg/core/"]
        [parts.svc]
        paths = ["pkg/svc/"]
        deps = ["contract", "core"]
        [parts.contract]
        paths = ["pkg/svc/api.json"]
        [parts.web]
        paths = ["web/src/web/"]
        deps = ["contract"]
        [parts.docs]
        paths = ["web/src/docs/"]
        [parts.main]
        wires = true
        paths = ["web/src/main.ts", "web/package.json"]
        [[tag]]
        tests = ["pw:e2e/*.spec.ts"]
        parts = ["@page"]
        [[tag]]
        tests = ["pw:e2e/docs*.spec.ts"]
        parts = ["docs"]
        [[tag]]
        tests = ["pw:app/e2e/*.spec.ts"]
        parts = ["web"]
        """,
    "pyproject.toml": "",
    "README.md": "",
    "pkg/__init__.py": "",
    "pkg/core/__init__.py": "",
    "pkg/core/store.py": "X = 1\n",
    "pkg/svc/__init__.py": "",
    "pkg/svc/serve.py": "from pkg.core import store\n",
    "pkg/svc/api.json": "{}",
    "pkg/svc/DESIGN.md": "",
    "web/package.json": '{"name": "@x/web", "scripts": {"test": "node --test"}}',
    "web/src/main.ts": 'import { a } from "./web/a.ts";\nimport { d } from "./docs/d.ts";\n',
    "web/src/web/a.ts": "export const a = 1;\n",
    "web/src/docs/d.ts": "export const d = 1;\n",
    "web/src/web/a.test.ts": 'import { a } from "./a.ts";\n',
    "tests/helpers.py": "from pkg.svc import serve\n",
    "tests/test_core.py": "from pkg.core import store\n",
    "tests/test_svc.py": "import helpers\n",
    "e2e/test.ts": "",
    "e2e/home.ts": "",
    "e2e/list.spec.ts": 'import { h } from "./home.ts";\n',
    "e2e/docs.spec.ts": "",
    "app/playwright.config.ts": "",
    "app/e2e/notes.spec.ts": "",
    "app/e2e/list.spec.ts": "",
    "stray.txt": "",
}


class SelectorTest(unittest.TestCase):
    """The selection's rules, on REPO."""

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp()
        _write(cls.root, REPO)
        import selection.found as found
        cls._dirs = found.SPEC_DIRS
        found.SPEC_DIRS = {"e2e": "playwright", "app/e2e": "app-e2e"}
        cls.m = Map(root=cls.root, files=sorted(REPO))
        cls.s = Selector(cls.m)

    @classmethod
    def tearDownClass(cls):
        import selection.found as found
        found.SPEC_DIRS = cls._dirs
        shutil.rmtree(cls.root)

    def selected(self, *files):
        return set(self.s.plan(list(files), base="b").selected)

    def test_the_tests_found_and_their_parts(self):
        tests = self.m.tests()
        self.assertEqual(set(tests), {"py:test_core", "py:test_svc", "node:@x/web", "pw:e2e/list.spec.ts",
                                      "pw:e2e/docs.spec.ts", "pw:app/e2e/notes.spec.ts", "pw:app/e2e/list.spec.ts"})
        self.assertEqual((tests["pw:app/e2e/notes.spec.ts"].suite, tests["pw:app/e2e/notes.spec.ts"].run),
                         ("app-e2e", "e2e/notes.spec.ts"))                     # (as its runner, in app/, names it)
        self.assertEqual(set(tests["py:test_core"].parts), {"core"})
        self.assertEqual(set(tests["py:test_svc"].parts), {"svc"})              # through its helper's import
        self.assertEqual(set(tests["pw:e2e/list.spec.ts"].parts), {"web", "main"})

    def test_docs_alone_select_nothing(self):
        self.assertEqual(self.selected("README.md", "pkg/svc/DESIGN.md"), set())

    def test_the_shared_base_selects_everything(self):
        self.assertEqual(self.selected("pyproject.toml"), set(self.m.tests()))

    def test_a_file_in_no_part_selects_everything(self):
        plan = self.s.plan(["stray.txt"], base="b")
        self.assertEqual(set(plan.selected), set(self.m.tests()))
        self.assertIn("in no part", plan.everything[0])

    def test_a_suite_s_runner_selects_that_suite(self):
        self.assertEqual(self.selected("e2e/test.ts"), {"pw:e2e/list.spec.ts", "pw:e2e/docs.spec.ts"})
        self.assertEqual(self.selected("app/playwright.config.ts"),
                         {"pw:app/e2e/notes.spec.ts", "pw:app/e2e/list.spec.ts"})

    def test_a_part_selects_its_tests_and_those_of_every_part_depending_on_it(self):
        self.assertEqual(self.selected("pkg/core/store.py"), {"py:test_core", "py:test_svc"})
        self.assertEqual(self.selected("pkg/svc/serve.py"), {"py:test_svc"})

    def test_a_contract_selects_its_provider_s_and_consumers_tests_and_a_change_behind_it_does_not(self):
        self.assertEqual(self.selected("pkg/svc/api.json"),
                         {"py:test_svc", "node:@x/web", "pw:e2e/list.spec.ts", "pw:e2e/docs.spec.ts",
                          "pw:app/e2e/notes.spec.ts", "pw:app/e2e/list.spec.ts"})
        self.assertNotIn("pw:e2e/list.spec.ts", self.selected("pkg/svc/serve.py"))

    def test_a_composition_root_is_not_reached_through_the_parts_it_wires(self):
        self.assertEqual(self.selected("web/src/docs/d.ts"), {"pw:e2e/docs.spec.ts", "node:@x/web"})
        self.assertEqual(self.selected("web/src/main.ts"),
                         {"pw:e2e/list.spec.ts", "pw:e2e/docs.spec.ts", "node:@x/web"})

    def test_a_tests_only_change_selects_those_tests(self):
        self.assertEqual(self.selected("tests/test_core.py"), {"py:test_core"})
        self.assertEqual(self.selected("web/src/web/a.test.ts"), {"node:@x/web"})
        self.assertEqual(self.selected("e2e/docs.spec.ts"), {"pw:e2e/docs.spec.ts"})

    def test_a_test_helper_selects_the_tests_importing_it(self):
        self.assertEqual(self.selected("tests/helpers.py"), {"py:test_svc"})
        self.assertEqual(self.selected("e2e/home.ts"), {"pw:e2e/list.spec.ts"})

    def test_a_full_run_selects_everything(self):
        plan = self.s.plan([], base="b", full=True)
        self.assertEqual(set(plan.selected), set(self.m.tests()))

    def test_the_jobs_lists(self):
        jobs = self.s.plan(["pkg/core/store.py"], base="b").jobs()
        self.assertEqual(jobs["python"], "test_core test_svc")
        self.assertEqual((jobs["browser"], jobs["frontend"]), ("", ""))
        jobs = self.s.plan(["e2e/docs.spec.ts"], base="b").jobs()
        self.assertEqual((jobs["python"], jobs["browser"]), ("", "e2e/docs.spec.ts"))
        self.assertEqual(jobs["browser_projects"], "--engine chromium")
        self.assertEqual(self.s.plan([], base="b", full=True).jobs()["browser_projects"], "")   # every engine
        self.assertEqual(jobs["app_e2e"], "")
        jobs = self.s.plan(["app/e2e/notes.spec.ts"], base="b").jobs()                 # an app's browser test
        self.assertEqual((jobs["browser"], jobs["app_e2e"]), ("", "e2e/notes.spec.ts"))
        jobs = self.s.plan(["web/src/web/a.ts"], base="b").jobs()                      # its part: every one of them
        self.assertEqual(jobs["app_e2e"], "all")

    def test_the_node_steps_run_every_package_to_its_end(self):
        """pnpm -r stops at the first package that fails and kills those still running: their results lost, what their
        tests started left running. Every node step runs each package to its end (--no-bail)."""
        from selection import runners
        plan = self.s.plan(["web/src/web/a.ts"], base="b")
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        with unittest.mock.patch.object(tempfile, "tempdir", tmp), redirect_stdout(io.StringIO()) as out:
            runners.run_plan(plan, suites=["node"], dry=True)
        steps = [line for line in out.getvalue().splitlines() if " pnpm -r " in line]
        self.assertEqual(len(steps), 3, out.getvalue())                 # (typecheck, test, format:check)
        self.assertEqual([line for line in steps if " --no-bail " not in line], [])

    def test_an_import_across_parts_not_declared_is_found(self):
        _write(self.root, {"pkg/core/back.py": "from pkg.svc import serve\n"})
        try:
            m = Map(root=self.root, files=sorted(REPO) + ["pkg/core/back.py"])
            m.parts["core"]["test_deps"] = ["svc"]
            self.assertEqual(set(checks.undeclared_imports(m)), {"core"})
            self.assertIn("svc", checks.undeclared_imports(m)["core"])
        finally:
            os.remove(os.path.join(self.root, "pkg/core/back.py"))


class QuarantineTest(unittest.TestCase):
    ENTRIES = [
        {"id": "py:mod_q.T.test_flaky", "reason": "r", "added": "2026-12-03"},
        {"id": "pw:frontend/compositor/e2e/a.spec.ts", "title": "a flaky one", "reason": "r", "added": "2026-12-03"},
    ]

    def test_matching(self):
        self.assertTrue(quarantine.for_unittest("mod_q.T.test_flaky", self.ENTRIES))
        self.assertIsNone(quarantine.for_unittest("mod_q.T.test_flakyx", self.ENTRIES))
        self.assertTrue(quarantine.for_playwright("a.spec.ts", ["a flaky one"], self.ENTRIES))
        self.assertIsNone(quarantine.for_playwright("a.spec.ts", ["another"], self.ENTRIES))

    def test_a_quarantined_failure_fails_nothing_another_does(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        _write(folder, {"mod_q.py": """
            import unittest
            class T(unittest.TestCase):
                def test_flaky(self):
                    self.fail("flaked")
                def test_fine(self):
                    pass
            """})
        sys.path.insert(0, folder)
        self.addCleanup(sys.path.remove, folder)
        self.addCleanup(sys.modules.pop, "mod_q", None)
        env = os.environ.pop("GITHUB_STEP_SUMMARY", None)
        self.addCleanup(lambda: env is None or os.environ.__setitem__("GITHUB_STEP_SUMMARY", env))
        out = io.StringIO()
        with redirect_stdout(out), open(os.devnull, "w") as null, _stderr(null):
            self.assertEqual(pyrun(["mod_q"], entries=self.ENTRIES), 0)
            self.assertEqual(pyrun(["mod_q"], entries=[]), 1)                  # not quarantined
        self.assertIn("In quarantine", out.getvalue())

    def test_a_failing_browser_test_s_worker_is_named_and_its_platform_log_kept_and_shown(self):
        """A test that failed: its worker named, the last LOG_LINES of that worker's platform log in the summary, and
        the log kept beside the report (platform-logs/) -- the worker's own, in its project's test-results, goes as the
        next run starts, and the home it served, with its platform's logs, as the worker ends."""
        from selection import runners
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        out = os.path.join(folder, "test-results", "chromium")
        os.makedirs(out)
        with open(os.path.join(out, "platform-w3.log"), "w") as fh:
            fh.write("".join(f"line {i}\n" for i in range(100)) + "notepad: its backend did not say hello\n")
        report = os.path.join(folder, "playwright-report", "e2e.json")
        os.makedirs(os.path.dirname(report))
        os.makedirs(os.path.join(folder, "playwright-report", "platform-logs"))
        with open(os.path.join(folder, "playwright-report", "platform-logs", "old.log"), "w") as fh:
            fh.write("a run before's")
        with open(report, "w") as fh:
            json.dump({"config": {"projects": [{"name": "chromium", "outputDir": out}]},
                       "stats": {"expected": 1, "unexpected": 1},
                       "suites": [{"title": "a.spec.ts", "file": "a.spec.ts", "specs": [
                           {"title": "a panel shown", "file": "a.spec.ts", "tests": [
                               {"projectName": "chromium", "status": "unexpected",
                                "results": [{"workerIndex": 3, "status": "failed"}]}]}]}]}, fh)
        with redirect_stdout(io.StringIO()) as said:
            self.assertEqual(judge([report], entries=[]), 1)
        text = said.getvalue()
        kept = os.path.join(folder, "playwright-report", "platform-logs", "chromium-w3.log")
        self.assertIn("- [chromium] a.spec.ts › a panel shown (worker chromium-w3)", text)
        self.assertIn(f"Worker chromium-w3's platform log ({kept}), its last {runners.LOG_LINES} lines:", text)
        self.assertIn("notepad: its backend did not say hello", text)
        self.assertNotIn("line 59\n", text)                                # (its end alone)
        self.assertTrue(os.path.isfile(kept))
        self.assertFalse(os.path.exists(os.path.join(folder, "playwright-report", "platform-logs", "old.log")))

    def test_browser_reports_judged(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)

        def report(name, status, title, errors=()):
            path = os.path.join(folder, name)
            with open(path, "w") as fh:
                json.dump({"stats": {"expected": 3, "unexpected": int(status == "unexpected")},
                           "errors": [{"message": e} for e in errors],
                           "suites": [{"title": "a.spec.ts", "file": "a.spec.ts", "specs": [
                               {"title": title, "file": "a.spec.ts", "line": 3,
                                "tests": [{"projectName": "chromium", "status": status}]}]}]}, fh)
            return path
        with redirect_stdout(io.StringIO()):
            self.assertEqual(judge([report("1.json", "unexpected", "a flaky one")], entries=self.ENTRIES), 0)
            self.assertEqual(judge([report("2.json", "unexpected", "a real one")], entries=self.ENTRIES), 1)
            self.assertEqual(judge([report("3.json", "expected", "x", errors=["webServer exited"])],
                                   entries=self.ENTRIES), 1)
            self.assertEqual(judge([os.path.join(folder, "missing.json")], entries=self.ENTRIES), 1)
            self.assertEqual(judge([report("4.json", "flaky", "a real one")], entries=self.ENTRIES), 0)


class SkippedTest(unittest.TestCase):
    """A skip is no check: each suite's skipped tests said with why, in its summary and the run's -- so a run that
    passed is not taken for one that checked them (pyright missing, the Browser app not beside Lighthouse, no sandbox)."""

    def test_the_python_runner_says_each_skip_and_why(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        _write(folder, {"mod_s.py": """
            import unittest
            class T(unittest.TestCase):
                def test_typed(self):
                    self.skipTest("pyright is not installed")
                def test_fine(self):
                    pass
            """})
        sys.path.insert(0, folder)
        self.addCleanup(sys.path.remove, folder)
        self.addCleanup(sys.modules.pop, "mod_s", None)
        env = os.environ.pop("GITHUB_STEP_SUMMARY", None)
        self.addCleanup(lambda: env is None or os.environ.__setitem__("GITHUB_STEP_SUMMARY", env))
        with redirect_stdout(io.StringIO()) as out, open(os.devnull, "w") as null, _stderr(null):
            self.assertEqual(pyrun(["mod_s"], entries=[]), 0)
        self.assertIn("- skipped (1): pyright is not installed -- `mod_s.T.test_typed`", out.getvalue())

    def test_the_judge_says_each_skipped_browser_test_and_why(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "r.json")
        with open(path, "w") as fh:
            json.dump({"stats": {"expected": 1, "skipped": 1}, "suites": [{"title": "b.spec.ts", "file": "b.spec.ts",
                       "specs": [{"title": "drives the Browser app", "file": "b.spec.ts", "tests": [
                           {"projectName": "chromium", "status": "skipped",
                            "annotations": [{"type": "skip", "description": "set LIGHTHOUSE_BROWSER_APP"}]}]}]}]}, fh)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(judge([path], entries=[]), 0)
        self.assertIn("- skipped (1): set LIGHTHOUSE_BROWSER_APP -- `b.spec.ts › drives the Browser app`",
                      out.getvalue())

    def test_a_check_whose_tool_is_missing_is_said_as_not_run_not_as_a_skip(self):
        """A check the selection is meant to run whose tool is missing here (pyright, a sandbox) skips saying "not run:"
        -- said apart, NOT RUN, and on the run's last line, never taken for an ordinary skip, nor a pass for a check."""
        from selection import runners
        lines = runners.skipped_lines([("test_types.T.test_a", "not run: pyright is not installed"),
                                        ("test_x.T.test_b", "no /proc")])
        at = lines.index("NOT RUN -- a check whose tool is missing here:")
        self.assertIn("- skipped (1): not run: pyright is not installed -- `test_types.T.test_a`", lines[at + 1])
        self.assertLess(at, lines.index("Skipped -- not checked:"))
        r = runners.Runner(dry=True)
        step = runners.Step("python")
        step.skipped = [("`a`", "not run: pyright is not installed", 3), ("`b`", "no /proc", 2)]
        r.steps.append(step)
        with unittest.mock.patch.object(runners, "_run_plan", lambda *a, **k: None), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(runners.run_plan(None, dry=True, runner=r), 0)  # type: ignore[arg-type]
        said = out.getvalue()
        self.assertIn("NOT RUN -- checks whose tool is missing here (3):", said)
        self.assertIn("skipped -- not checked (2):", said)
        self.assertIn("all selected suites passed -- but 3 checks did not run, their tool missing here", said)

    def test_a_step_s_skips_are_read_from_its_output(self):
        from selection import runners
        r = runners.Runner()
        said = ("printf '%s\\n' 'lighthouse/platform test: ok 2 - runs a program # SKIP no sandbox here: bwrap' "
                "'    ok 3 - nested # SKIP no Python' 'ok 4 - fine' '# skipped 2' "
                "'apps/chat/panel test:       Tests  1 failed | 320 passed | 2 skipped (323)' "
                "'- skipped (3): pyright is not installed -- `a`, `b`, `c`'")
        with redirect_stdout(io.StringIO()):
            step = r.sh("node test", ["sh", "-c", said], os.path.dirname(os.path.abspath(__file__)), dict(os.environ))
        self.assertEqual(step.skipped, [("lighthouse/platform: runs a program", "no sandbox here: bwrap", 1),
                                        ("nested", "no Python", 1),
                                        ("apps/chat/panel", "Vitest says no reason", 2),
                                        ("`a`, `b`, `c`", "pyright is not installed", 3)])


class StepWaitTest(unittest.TestCase):
    """A step that hangs is killed at its deadline, with all it runs, and failed so -- the run goes on."""

    def test_a_step_past_its_wait_is_killed_and_failed_so(self):
        from selection import runners
        r = runners.Runner()
        code = ("import subprocess, sys, time; c = subprocess.Popen(['sleep', '60']); print(c.pid, flush=True); "
                "time.sleep(60)")
        start = time.time()
        with redirect_stdout(io.StringIO()) as out:
            step = r.sh("sleeper", [sys.executable, "-c", code], os.path.dirname(os.path.abspath(__file__)),
                        dict(os.environ), wait=1.5)
        took = time.time() - start
        child = int(next(line for line in out.getvalue().splitlines() if line.strip().isdigit()))
        self.addCleanup(_kill, child)
        self.assertTrue(step.hung)
        self.assertFalse(step.ok)
        self.assertLess(took, 20)
        self.assertIn("hung: sleeper ran past its 0.025 min", out.getvalue())
        self.assertTrue(until(lambda: not _alive(child), 10))              # (what it ran, too)

    def test_the_python_step_is_told_when_the_node_step_ran_the_platform_s_tests(self):
        from selection import runners
        jobs = {"node": "@lighthouse/app @lighthouse/platform", "python": "test_platform_ts"}
        self.assertEqual(runners.python_extra(jobs, {"node", "python"}), {"LIGHTHOUSE_TESTS_PLATFORM_SUITE_RAN": "1"})
        self.assertEqual(runners.python_extra(jobs, {"python"}), {})        # (Python alone: the whole suite there)
        self.assertEqual(runners.python_extra({"node": "@lighthouse/app"}, {"node", "python"}), {})


class SuiteGuardTest(unittest.TestCase):
    """The suite's guard (tests/_suite_home) runs as a process running tests starts -- `pyrun`'s command, as discovery
    does -- and never from pyrun called inside a run: there a module that read a home may already be imported (test_layers
    imports lighthouse.core.home), and the guard, run then, refused the run in whatever test called pyrun."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        _write(self.tmp, {"mod_home.py": """
            import os, unittest
            class T(unittest.TestCase):
                def test_its_home(self):
                    print("HOME=" + os.environ["LIGHTHOUSE_HOME"])
            """})
        self.user = os.path.join(self.tmp, "user", ".lighthouse")            # a stand-in for the user's own home
        os.makedirs(self.user)

    def run_in_tests(self, *argv):
        tests = os.path.dirname(os.path.abspath(__file__))
        env = dict(os.environ, LIGHTHOUSE_HOME=self.user, LIGHTHOUSE_TESTS_NOT_TEMPORARY=self.user,
                   PYTHONPATH=os.pathsep.join([os.path.dirname(tests), self.tmp]))
        env.pop("GITHUB_STEP_SUMMARY", None)
        return subprocess.run([sys.executable, *argv], cwd=tests, env=env, capture_output=True, text=True, timeout=300)

    def test_pyrun_called_after_a_home_was_read_runs(self):
        ran = self.run_in_tests("-c", "import sys, lighthouse.core.home; from selection.runners import pyrun; "
                                      "sys.exit(pyrun(['mod_home']))")
        self.assertEqual(ran.returncode, 0, ran.stderr[-3000:])
        self.assertNotIn("before the suite's guard ran", ran.stderr)

    def test_the_pyrun_command_runs_the_guard_first(self):
        ran = self.run_in_tests("-m", "selection", "pyrun", "mod_home")
        self.assertEqual(ran.returncode, 0, ran.stderr[-3000:])
        self.assertEqual(ran.stderr.count(f"LIGHTHOUSE_HOME ({self.user}) is not a temporary folder"), 1)
        home = next(line[5:] for line in ran.stdout.splitlines() + ran.stderr.splitlines() if line.startswith("HOME="))
        self.assertNotEqual(os.path.realpath(home), os.path.realpath(self.user))


class UnguardedTest(unittest.TestCase):
    """The check that every test module imports the suite's guard (tests/_suite_home) at its top, before anything outside
    the standard library: run on its own, nothing else of the suite runs before it."""

    GUARDED = """
        \"\"\"A test.\"\"\"
        from __future__ import annotations
        import os
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import _suite_home  # noqa: E402,F401
        from lighthouse.core import home  # noqa: E402
        import channels  # noqa: E402

        def later():
            import lighthouse.cli
        """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def why(self, text):
        _write(self.tmp, {"tests/test_m.py": text})
        return checks.unguarded(os.path.join(self.tmp, "tests", "test_m.py"))

    def test_guarded_first_it_passes(self):
        self.assertEqual(self.why(self.GUARDED), "")
        self.assertEqual(self.why("import unittest\nimport _suite_home\n"), "")   # nothing else at all

    def test_unguarded_or_guarded_late_it_is_found(self):
        self.assertEqual(self.why("import os\nfrom lighthouse.core import home\n"), "line 2 imports lighthouse before _suite_home")
        self.assertEqual(self.why("import unittest\n"), "imports no _suite_home at its top")
        self.assertEqual(self.why("import channels\nimport _suite_home\n"),          # a helper of tests/ first
                         "line 1 imports channels before _suite_home")
        self.assertEqual(self.why("try:\n    import aiohttp\nexcept ImportError:\n    pass\nimport _suite_home\n"),
                         "line 1 imports aiohttp before _suite_home")              # in a try at the top: as imported
        self.assertEqual(self.why("import unittest\ndef f():\n    import _suite_home\n"),   # in a function: too late
                         "imports no _suite_home at its top")

    def test_the_map_s_check_names_the_module_and_the_line_to_add(self):
        _write(self.tmp, {"tests/test_good.py": self.GUARDED, "tests/test_bad.py": "import lighthouse\n",
                          "tests/helper.py": "import lighthouse\n"})                   # no test module: not checked
        m = Map(root=self.tmp, data={}, files=["tests/helper.py", "tests/test_bad.py", "tests/test_good.py"])
        found = checks.unguarded_test_modules(m)
        self.assertEqual(len(found), 1, found)
        self.assertTrue(found[0].startswith("tests/test_bad.py: line 1 imports lighthouse before _suite_home"), found)
        self.assertIn("import _suite_home  # noqa: E402,F401", found[0])


class GoliveTest(unittest.TestCase):
    def test_one_check_at_a_time(self):
        import fcntl
        from selection import golive
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        worktree = os.path.join(folder, "golive")
        with open(worktree + ".lock", "a+") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(golive.golive(folder, "a", "b", worktree=worktree), 2)
        self.assertIn("another go-live check is running", out.getvalue())

    def test_a_step_s_failed_tests_are_read_from_its_output(self):
        from selection.runners import FAILED_LINE
        named = ["FAIL: test_x (test_m.C.test_x)", "- `test_m.C.test_y` (error)",
                 "- [chromium] e2e/a.spec.ts:3 › a test", "not ok 7 - records", "  × src/a.test.ts > a case"]
        for line in named:
            self.assertTrue(FAILED_LINE.match(line), line)
        for line in ("ok 3 - fine", "Ran 3 tests in 1.0s", "### Python tests"):
            self.assertFalse(FAILED_LINE.match(line), line)


class CleanEnvTest(unittest.TestCase):
    """What a run's commands are started with (runners.py's `clean_env`): none of the variables Lighthouse sets for a
    process it starts -- an agent's shell carries them -- so no test reaches the live platform, agent or app."""

    #: What Lighthouse sets that lighthouse/cli/config.py's ENVIRONMENT leaves out, each where it is set.
    RUNTIME = (
        "LIGHTHOUSE_SUPERVISOR", "LIGHTHOUSE_SUPERVISOR_PID",          # core/supervisor/supervisor.py: its processes
        "LIGHTHOUSE_PLATFORM_PID", "LIGHTHOUSE_APP",                   # platform/src/apps/backends/process.ts: an app's
        "LIGHTHOUSE_URL",                                           # platform/src/apps/connected.ts: an app it starts
        "LIGHTHOUSE_CLOCK_BEHIND",                                  # platform/src/main.ts: its apps' clock
        "LIGHTHOUSE_APP_PARENT",                                    # sdk/lighthouse_app/app.py: an app's children
        "LIGHTHOUSE_SOURCE_TOKEN", "LIGHTHOUSE_SOURCE_DATA", "LIGHTHOUSE_SOURCE_NAME",  # agents/context/sources/hosting.py
        "CLAUDE_CODE_SHELL_PREFIX",                              # agents/.../claude/machine.py: its ! commands
        "AG_ACTOR", "AG_PLATFORM", "AG_HOME", "AG_COMMAND",      # ag's, before Lighthouse (an old agent's shell)
    )  # fmt: skip

    def carried(self):
        """Every variable an agent's shell may carry, as Lighthouse sets them: ENVIRONMENT's "set by ..." entries, the
        update's CLEAN_ENV (what its commands never inherit), and RUNTIME."""
        from lighthouse.cli import config, update
        catalog = {name for name, _, who, _ in config.ENVIRONMENT if str(who).startswith("set by")}
        return catalog | set(update.CLEAN_ENV) - {"VIRTUAL_ENV"} | set(self.RUNTIME)

    def test_it_drops_every_variable_lighthouse_sets_for_a_process_it_starts(self):
        from selection import runners
        names = sorted(self.carried() | {"LIGHTHOUSE_HOME", "PYTHONPATH"})
        self.assertIn("LIGHTHOUSE_RUN_TOKEN", names)                 # (the agent service's: in the catalog)
        with unittest.mock.patch.dict(os.environ, {n: "the-live-one" for n in names}):
            env = runners.clean_env()
        self.addCleanup(shutil.rmtree, env["LIGHTHOUSE_HOME"], True)
        self.assertEqual([n for n in names if env.get(n) == "the-live-one"], [])
        self.assertEqual(env["PYTHONPATH"], runners.ROOT)          # (this checkout's, and a home of its own)
        self.assertTrue(os.path.basename(env["LIGHTHOUSE_HOME"]).startswith("lighthouse-run-"))

    def test_its_list_names_each_of_them(self):
        from selection import runners
        self.assertEqual(sorted(self.carried() - set(runners.UNSET)), [],
                         "add each to tests/selection/runners.py's UNSET")

    def test_it_keeps_what_the_user_sets_for_a_run(self):
        from selection import runners
        own = {"LIGHTHOUSE_TEST_PYTHON": "/x/python", "LIGHTHOUSE_APPS_PATH": "/x/apps", "PATH": os.environ.get("PATH", "")}
        with unittest.mock.patch.dict(os.environ, own):
            env = runners.clean_env()
        self.addCleanup(shutil.rmtree, env["LIGHTHOUSE_HOME"], True)
        self.assertEqual({k: env.get(k) for k in own}, own)


class RunFolderTest(unittest.TestCase):
    """A run's own temporary folder (selection/runfolder.py): TMPDIR for all it starts, its leftovers ended with it,
    and a run killed before its end swept by the next."""

    def setUp(self):
        from selection import runfolder
        self.rf = runfolder
        self.where = tempfile.mkdtemp(prefix="rf-", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.where, True)
        was = {k: os.environ.get(k) for k in ("TMPDIR", runfolder.ROOT_ENV)}

        def back():
            for k, v in was.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            tempfile.tempdir = None
        self.addCleanup(back)

    def orphan(self, folder):
        """A process naming `folder` that outlives what started it (a session of its own, its parent gone)."""
        code = ("import subprocess, sys, time; c = subprocess.Popen(['sleep', '600']); print(c.pid, flush=True); "
                "time.sleep(600)")
        p = subprocess.Popen([sys.executable, "-c", code, os.path.join(folder, "x")], stdout=subprocess.PIPE, text=True,
                             start_new_session=True)
        child = int(p.stdout.readline())

        def gone():
            for pid in (p.pid, child):
                _kill(pid)
            p.wait(30)
            p.stdout.close()
        self.addCleanup(gone)
        return p, child

    def test_its_folder_is_short_and_the_temporary_folder_of_all_it_starts(self):
        run = self.rf.Run(self.where)
        self.addCleanup(run.end)
        self.assertTrue(os.path.basename(run.folder).startswith(self.rf.PREFIX))
        self.assertEqual(tempfile.gettempdir(), run.folder)
        self.assertTrue(self.rf.in_run())
        said = subprocess.run([sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"],
                              capture_output=True, text=True).stdout.strip()
        self.assertEqual(said, run.folder)
        self.assertEqual(self.rf.root(), "/tmp")                            # (shorter than a Mac's /var/folders/...)

    def test_what_still_runs_from_it_is_ended_with_it_and_said(self):
        run = self.rf.Run(self.where)
        p, child = self.orphan(run.folder)
        self.assertIn(p.pid, [pid for pid, _ in run.left()])
        left = run.end()
        self.assertIn(p.pid, [pid for pid, _ in left])
        self.assertTrue(until(lambda: not _alive(p.pid) and not _alive(child), 10))   # (the sleep under it too)
        self.assertFalse(os.path.exists(run.folder))

    def test_what_a_step_leaves_running_is_killed_and_said(self):
        from selection import runners
        run = self.rf.Run(self.where)
        self.addCleanup(run.end)
        r = runners.Runner()
        r.run = run
        code = ("import subprocess, sys, tempfile; subprocess.Popen([sys.executable, '-c', 'import time; "
                "time.sleep(600)', tempfile.gettempdir()], start_new_session=True, stdout=subprocess.DEVNULL, "
                "stderr=subprocess.DEVNULL)")
        with redirect_stdout(io.StringIO()) as out:
            step = r.sh("leaver", [sys.executable, "-c", code], os.path.dirname(os.path.abspath(__file__)),
                        dict(os.environ))
        self.addCleanup(lambda: [_kill(pid) for pid, _ in step.left])
        self.assertTrue(step.ok)
        self.assertEqual(len(step.left), 1, step.left)
        self.assertIn("(left running by leaver, killed: 1)", out.getvalue())
        self.assertTrue(until(lambda: not _alive(step.left[0][0]), 10))

    def test_a_run_killed_before_its_end_is_swept_by_the_next_and_a_live_one_is_not(self):
        code = ("import os, signal, subprocess, sys\n"
                f"sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})\n"
                "from selection import runfolder\n"
                f"r = runfolder.Run({self.where!r})\n"
                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)', r.folder], "
                "start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                "print(r.folder, flush=True)\n"
                "os.kill(os.getpid(), signal.SIGKILL)\n")
        dead = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip()
        self.assertTrue(os.path.isdir(dead))
        left = self.rf.running_from(dead)
        self.addCleanup(lambda: [_kill(pid) for pid, _ in left])
        self.assertEqual(len(left), 1, left)
        live = self.rf.Run(self.where)                                      # (its start sweeps the dead one)
        self.addCleanup(live.end)
        self.assertEqual([f for f, _ in live.swept], [dead])
        self.assertFalse(os.path.exists(dead))
        self.assertTrue(until(lambda: not _alive(left[0][0]), 10))
        self.assertEqual(self.rf.sweep(self.where), [])                     # (the live one's lock held)
        self.assertTrue(os.path.isdir(live.folder))


def _alive(pid: int) -> bool:
    got = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return got.returncode == 0 and bool(got.stdout.strip()) and not got.stdout.strip().startswith("Z")


def _kill(pid: int) -> None:
    try:
        os.kill(pid, 9)
    except OSError:
        pass


def until(test, seconds: float, every: float = 0.05) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(every)
    return bool(test())


class _stderr:
    def __init__(self, to):
        self.to = to

    def __enter__(self):
        self.was, sys.stderr = sys.stderr, self.to

    def __exit__(self, *a):
        sys.stderr = self.was


if __name__ == "__main__":
    unittest.main()
