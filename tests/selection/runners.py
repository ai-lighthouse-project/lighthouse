"""Running a plan's tests: the Python suites with quarantine (`pyrun`, which CI's jobs run too), the browser tests'
reports judged with it (`judge`), and the whole plan on this machine (`run_plan`: what a worker runs before landing)."""

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import unittest
from typing import Dict, List, Optional, Tuple

from . import quarantine
from .model import ROOT
from .plan import Plan

#: What a test's process must not inherit from an agent's shell: the live home, its sockets, the agent it is
#: (a test dropping PYTHONPATH would run the live checkout's code), a harness's session -- every variable Lighthouse sets
#: for a process it starts (lighthouse/cli/config.py's ENVIRONMENT, "set by ...", and those it leaves out), each of
#: which would tie a test to the live platform, its agent or its app (test_selection.CleanEnvTest checks the list):
UNSET = ("PYTHONPATH", "LIGHTHOUSE_HOME", "LIGHTHOUSE_LOG_SOCKET", "LIGHTHOUSE_DB_SOCKET", "LIGHTHOUSE_CONTEXT_SOCKET", "LIGHTHOUSE_AGENT",
         "LIGHTHOUSE_PLATFORM",
         "LIGHTHOUSE_SUPERVISOR", "LIGHTHOUSE_SUPERVISOR_TOKEN", "LIGHTHOUSE_SUPERVISOR_PID", "LIGHTHOUSE_STUB_HARNESS",
         "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "AG_ACTOR", "AG_PLATFORM", "AG_HOME", "AG_COMMAND",
         "ANTHROPIC_BASE_URL", "LIGHTHOUSE_TEST_SERVER",
         # the agent's run (the agent service's token: a call made with it is the live agent's)
         "LIGHTHOUSE_RUN_TOKEN",
         # an app's process, as the platform starts it: the platform's pid and address, its name, the clock it holds
         # behind; and its children's mark (lighthouse_app's)
         "LIGHTHOUSE_PLATFORM_PID", "LIGHTHOUSE_URL", "LIGHTHOUSE_APP", "LIGHTHOUSE_CLOCK_BEHIND", "LIGHTHOUSE_APP_PARENT",
         "LIGHTHOUSE_MOVE_PROGRESS",
         # a context source's process, and a context job's (the worker's)
         "LIGHTHOUSE_SOURCE_TOKEN", "LIGHTHOUSE_SOURCE_DATA", "LIGHTHOUSE_SOURCE_NAME", "LIGHTHOUSE_JOB",
         # a harness's own: a command typed with ! sent to the live agent's executor (Claude Code's), the adaptor its
         # extension loads (Pi's, OpenCode's)
         "CLAUDE_CODE_SHELL_PREFIX", "LIGHTHOUSE_BANG_URL", "LIGHTHOUSE_BANG_PYTHON", "LIGHTHOUSE_BANG_NEXT", "LIGHTHOUSE_ADAPTOR",
         # the platform's own Python (`lighthouse start`'s), not a test's
         "LIGHTHOUSE_PLATFORM_PYTHON")


#: Under tests: what a run's processes are marked by (lighthouse/core/home.py's TESTING_ENV; the suite's guard's TESTING).
TESTING = "GX_TESTING"

#: The example app laid out as an app's own repository is (lighthouse/testing/README.md): its browser tests, the app-e2e
#: suite, run from its folder on the Playwright the workspace installs for it (pnpm-workspace.yaml).
NOTEPAD = os.path.join(ROOT, "tests", "apps", "notepad")


def free_port() -> int:
    """A port no one listens on now, on this machine: the one the system gives a socket bound to port 0."""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def clean_env(**extra: str) -> Dict[str, str]:
    """This environment without the live home's variables: PYTHONPATH this checkout, LIGHTHOUSE_HOME a fresh temporary
    folder (what the suite's own guard keeps as it is) -- so nothing a run starts can reach the user's own home -- and
    marked as tests (GX_TESTING=1: whatever falls back to the user's own home refused, lighthouse/core/home.py's UNDER
    TESTS: the browser tests' and the platform's suites too, which the suite's guard never runs in)."""
    import tempfile
    env = {k: v for k, v in os.environ.items() if k not in UNSET}
    env["PYTHONPATH"] = ROOT
    env["LIGHTHOUSE_HOME"] = tempfile.mkdtemp(prefix="lighthouse-run-")
    env[TESTING] = "1"
    env.update(extra)
    return env


def summary_out(text: str) -> None:
    """Into the job's summary on CI ($GITHUB_STEP_SUMMARY), and here."""
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


# ---------------------------------------------------------------------------------------------------- Python


class _Recording(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.outcomes: Dict[str, str] = {}
        self.reasons: Dict[str, str] = {}           # each skipped test's reason

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes.setdefault(test.id(), "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes[test.id()] = "failed"

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes[test.id()] = "error"

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes[test.id()] = "skipped"
        self.reasons[test.id()] = str(reason)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.outcomes[test.id()] = "failed"

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.outcomes[test.id()] = "unexpected success"


def suite_guard() -> None:
    """The suite's guard (tests/_suite_home), run from tests/ as a process running tests starts -- as discovery imports
    it first (its `_` sorts before every name): it moves the suite off the user's own home before any module reading a
    home is imported. The `pyrun` command's, not pyrun's: pyrun called inside a run (its own tests) would run it after
    a module that read a home, which it refuses."""
    if os.path.isfile(os.path.join(os.getcwd(), "_suite_home", "__init__.py")):
        import importlib
        importlib.import_module("_suite_home")
    more_files()


#: The open files a process running tests may have (its soft limit raised to it, never past its hard one).
FILES = 10240


def more_files() -> None:
    """This process's limit of open files raised to FILES where it is lower (a Mac's is 2,560 by default): a backstop.
    Each module's tests close what they open (tests/_suite_home/files.py fails one leaving more than a few), so a
    whole run in one process stays far under either."""
    try:
        import resource
    except ImportError:                                     # (not on Windows)
        return
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = FILES if hard == resource.RLIM_INFINITY else min(FILES, hard)
    if soft != resource.RLIM_INFINITY and soft < want:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
        except (ValueError, OSError):
            pass


def pyrun(names: List[str], failfast: bool = False, title: str = "Python tests",
          entries: Optional[List[dict]] = None) -> int:
    """Run unittest names (from tests/: `test_x`, `test_x.C.t`, `context.test_y`); exit 1 if a test failed that is
    not in quarantine, or none ran. Quarantined tests' results are listed apart."""
    if not names:
        print("nothing selected: nothing to run")
        return 0
    entries = quarantine.load() if entries is None else entries
    start = time.time()
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    runner = unittest.TextTestRunner(verbosity=1, resultclass=_Recording, failfast=failfast)
    result = runner.run(suite)
    took = time.time() - start
    bad, held = [], []
    for tid, outcome in sorted(result.outcomes.items()):
        e = quarantine.for_unittest(tid, entries)
        if e:
            held.append((tid, outcome, e))
        elif outcome in ("failed", "error", "unexpected success"):
            bad.append((tid, outcome))
    counts: Dict[str, int] = {}
    for o in result.outcomes.values():
        counts[o] = counts.get(o, 0) + 1
    lines = [f"### {title}: {len(names)} selected, {result.testsRun} tests run in {took:.0f} s",
             ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))]
    if bad:
        lines += ["", "Failed:"] + [f"- `{t}` ({o})" for t, o in bad]
    if held:
        lines += ["", "In quarantine (tests/quarantine.toml: run, not counted):"]
        lines += [f"- `{t}`: **{o}** -- {e['reason']}" for t, o, e in held]
    lines += skipped_lines([(t, result.reasons.get(t, "")) for t, o in result.outcomes.items() if o == "skipped"])
    summary_out("\n".join(lines))
    if result.testsRun == 0:
        print("no test ran", file=sys.stderr)
        return 1
    return 1 if bad else 0


#: A skip's reason that says a check the selection is meant to run could not run here -- its tool missing (pyright, a
#: sandbox) -- not a test that does not apply here: said apart, as NOT RUN, never among the ordinary skips.
NOT_RUN = "not run:"


def not_run(reason: str) -> bool:
    return reason.strip().lower().startswith(NOT_RUN)


def skipped_lines(found: List[Tuple[str, str]], examples: int = 3) -> List[str]:
    """Tests skipped, said with why -- a skip is no check, and a run that passed must not be taken for one: a line per
    reason, `- skipped (<n>): <reason> -- <a few of them>` (what SKIPPED reads back from a step's output)."""
    if not found:
        return []
    lines: List[str] = []
    for title, these in (("NOT RUN -- a check whose tool is missing here:", [f for f in found if not_run(f[1])]),
                         ("Skipped -- not checked:", [f for f in found if not not_run(f[1])])):
        by: Dict[str, List[str]] = {}
        for test, reason in these:
            by.setdefault(" ".join((reason or "no reason given").split()), []).append(test)
        if by:
            lines += ["", title]
        for reason, tests in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            more = f", +{len(tests) - examples} more" if len(tests) > examples else ""
            lines.append(f"- skipped ({len(tests)}): {reason} -- "
                         + ", ".join(f"`{t}`" for t in sorted(tests)[:examples]) + more)
    return lines


# ---------------------------------------------------------------------------------------------------- browser tests


def _walk(suite: dict, titles: List[str], out: List[Tuple[str, List[str], dict]]) -> None:
    for spec in suite.get("specs", []):
        for t in spec.get("tests", []):
            out.append((spec.get("file", ""), titles + [spec.get("title", "")], t))
    for s in suite.get("suites", []):
        _walk(s, titles + ([s["title"]] if s.get("title") and not s["title"].endswith(".ts") else []), out)


#: Lines of a failing test's worker's platform log said in the summary.
LOG_LINES = 40
#: Where the platform logs of the workers with a failure are kept, beside the report (the workers' own, in each
#: project's test-results, go as the next run starts).
KEPT_LOGS = "platform-logs"


def _worker_log(report: dict, t: dict) -> Optional[Tuple[str, str]]:
    """(the worker's name -- its project's and index -- its platform's log) of test `t`'s last run, as the browser
    tests' fixture writes it (frontend/compositor/e2e/test.ts: <project's outputDir>/platform-w<workerIndex>.log)."""
    results = t.get("results") or []
    worker = results[-1].get("workerIndex") if results else None
    project = str(t.get("projectName") or "")
    out = next((p.get("outputDir") for p in (report.get("config") or {}).get("projects") or []
                if p.get("name") == project), None)
    if not isinstance(worker, int) or not out:
        return None
    return f"{project}-w{worker}", os.path.join(out, f"platform-w{worker}.log")


def _tail(path: str, n: int) -> List[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return [line.rstrip("\n") for line in fh.readlines()[-n:]]
    except OSError:
        return []


def judge(reports: List[str], title: str = "Browser tests", entries: Optional[List[dict]] = None) -> int:
    """Playwright's JSON reports (scripts/e2e.mjs': playwright-report/<run>.json) judged with the quarantine: 1 if a
    test failed that is not in it, a report is missing, or a run had an error outside its tests (a platform that did
    not start)."""
    entries = quarantine.load() if entries is None else entries
    bad, held, errors = [], [], []
    skipped: List[Tuple[str, str]] = []
    stats: Dict[str, int] = {}
    logs: Dict[str, Tuple[str, str]] = {}           # a worker with a failure: (its platform's log, where it is kept)
    if not reports:
        errors.append("no report")
    for folder in {os.path.join(os.path.dirname(os.path.abspath(r)), KEPT_LOGS) for r in reports}:
        shutil.rmtree(folder, ignore_errors=True)   # (a run before's: these are this run's alone)
    for path in reports:
        try:
            with open(path, encoding="utf-8") as fh:
                report = json.load(fh)
        except (OSError, ValueError) as e:
            errors.append(f"{path}: {e}")
            continue
        for k, v in (report.get("stats") or {}).items():
            if isinstance(v, int) and k in ("expected", "unexpected", "flaky", "skipped"):
                stats[k] = stats.get(k, 0) + v
        errors += [f"{os.path.basename(path)}: {(e.get('message') or '').splitlines()[0] if e.get('message') else e}"
                   for e in report.get("errors", [])]
        found: List[Tuple[str, List[str], dict]] = []
        for s in report.get("suites", []):
            _walk(s, [], found)
        for spec_file, titles, t in found:
            status = t.get("status")
            if status == "skipped":
                notes = [*(t.get("annotations") or []),
                         *[a for r in t.get("results") or [] for a in r.get("annotations") or []]]
                why = next((a.get("description") for a in notes if a.get("type") in ("skip", "fixme")), "")
                skipped.append((f"{spec_file} › {' › '.join(titles)}", why or ""))
            if status not in ("unexpected", "flaky"):
                continue
            name = f"[{t.get('projectName')}] {spec_file} › {' › '.join(titles)}"
            w = _worker_log(report, t)
            if w:                                   # its worker's platform log: kept, and said below
                kept = os.path.join(os.path.dirname(os.path.abspath(path)), KEPT_LOGS, f"{w[0]}.log")
                logs[w[0]] = (w[1], kept)
                name += f" (worker {w[0]})"
            e = quarantine.for_playwright(spec_file, titles, entries)
            if e:
                held.append((name, status, e))
            elif status == "unexpected":
                bad.append(name)
            else:
                held.append((name, "flaky (passed on its retry)", None))
    lines = [f"### {title}: " + ", ".join(f"{n} {k}" for k, n in sorted(stats.items()))]
    if bad:
        lines += ["", "Failed:"] + [f"- {n}" for n in bad]
    if errors:
        lines += ["", "Errors:"] + [f"- {e}" for e in errors]
    if held:
        lines += ["", "Flaky, or in quarantine (tests/quarantine.toml: not counted):"]
        lines += [f"- {n}: **{s}**" + (f" -- {e['reason']}" if e else "") for n, s, e in held]
    for worker, (log, kept) in sorted(logs.items()):
        if os.path.isfile(log):
            os.makedirs(os.path.dirname(kept), exist_ok=True)
            shutil.copyfile(log, kept)
        tail = _tail(log, LOG_LINES)
        where = kept if tail else "none: " + log
        lines += ["", f"Worker {worker}'s platform log ({where}), its last {len(tail)} lines:"]
        lines += ["```", *tail, "```"] if tail else []
    lines += skipped_lines(skipped)
    summary_out("\n".join(lines))
    return 1 if bad or errors else 0


# ---------------------------------------------------------------------------------------------------- a plan, here


#: Lines of a step's output that name a test that failed: unittest's, the Python runner's and the judge's lists, Node's
#: test runner's, Vitest's.
FAILED_LINE = re.compile(r"^(FAIL|ERROR): \S+ \(.*\)$|^- `[^`]+` \((failed|error|unexpected success)\)$|^- \[\w[\w-]*\] .*"
                         r"|^\s*not ok \d+ - .*$|^\s*(×|FAIL)\s+\S.*$")
#: Lines of a step's output that say tests were skipped, each tool's way -> (what, why, how many): the Python runner's
#: and the judge's (`skipped_lines`); Node's test runner's TAP ("ok 3 - name # SKIP why", a pnpm package's prefix
#: before it); Vitest's count (it says no why).
SKIPPED = (
    (re.compile(r"^- skipped \((\d+)\): (.*?) -- (.*)$"), lambda m: (m.group(3), m.group(2), int(m.group(1)))),
    (re.compile(r"^(?:(\S+) test: )?\s*ok \d+ - (.*?) # SKIP\b\s*(.*)$"),
     lambda m: ((m.group(1) + ": " if m.group(1) else "") + m.group(2), m.group(3) or "no reason given", 1)),
    (re.compile(r"^(?:(\S+) test: )?\s*Tests\s+.*?\b(\d+) skipped\b"),
     lambda m: (m.group(1) or "a package", "Vitest says no reason", int(m.group(2)))),
)


def skipped_in(line: str) -> Optional[Tuple[str, str, int]]:
    """(what, why, how many) if `line` says tests were skipped (SKIPPED), else None."""
    for pat, take in SKIPPED:
        m = pat.match(line)
        if m:
            got = take(m)
            return got if got[2] else None
    return None


#: How long a step may run before it is taken for hung: its processes killed, it failed so ("hung after N min"), the run
#: going on -- so one hang never holds a run for hours (apps.test.ts's never-ending file held two for 35 min). Each
#: suite's own limits come first (node --test-timeout's 5 min a file, Playwright's 30 s a test); this is the backstop,
#: above the longest step seen on a loaded machine (the Python suite's 54 min at load ~200). LIGHTHOUSE_TESTS_STEP_WAIT
#: (seconds) sets another.
STEP_WAIT = 2 * 3600.0


class Step:
    """One step of a run: its name, how many tests it was given, how long it took, how it ended, what failed, and what
    it left running (killed: the run's folder's `left`)."""

    def __init__(self, name: str, count: int = 0):
        self.name, self.count, self.seconds, self.ok, self.failed = name, count, 0.0, True, []  # type: ignore
        self.left: List[Tuple[int, str]] = []
        self.skipped: List[Tuple[str, str, int]] = []      # (what, why, how many), as its output said (SKIPPED)
        self.hung = False                                   # killed at its deadline (STEP_WAIT)


class Runner:
    """Runs a plan's steps, here: each command's output to this terminal, or all of it to `log` (a go-live's check);
    each step recorded (`steps`)."""

    def __init__(self, dry: bool = False, log=None, first_failure: bool = False):
        self.dry, self.log, self.first_failure = dry, log, first_failure
        self.steps: List[Step] = []
        self.run = None                     # the run's own temporary folder (runfolder.Run), while the plan runs
        self.not_run: List[Tuple[str, str, int]] = []      # tests selected and not run here (what, why, how many)

    def say(self, text: str) -> None:
        print(text, file=self.log or sys.stdout, flush=True)

    def _seen(self, line: str, step: Step, failed: List[str]) -> None:
        """A line of a step's output: passed on, and kept if it names a test that failed or says some were skipped."""
        sink = self.log or sys.stdout
        sink.write(line)
        sink.flush()
        line = line.rstrip()
        if FAILED_LINE.match(line) and "recursive run" not in line and line not in failed:
            failed.append(line)
        got = skipped_in(line)
        if got:
            step.skipped.append(got)

    def sh(self, name: str, cmd: List[str], cwd: str, env: Dict[str, str], count: int = 0,
           judged=None, wait: Optional[float] = None) -> Step:
        """`cmd` run as the step `name`; `judged`: a function that says, after it, whether it passed (the browser
        tests' reports with the quarantine) -- else its exit status does. Past `wait` seconds (STEP_WAIT) it is taken
        for hung: it and every process under it killed, the step failed."""
        step = Step(name, count)
        self.say(f"\n$ (cd {os.path.relpath(cwd, ROOT) or '.'}) {' '.join(shlex.quote(c) for c in cmd)}")
        start = time.time()
        if not self.dry:
            # its output passed on as it comes (to the terminal, or `log`), each line read for what failed and what
            # was skipped; then the judge's, the same way
            failed: List[str] = []
            proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            assert proc.stdout is not None
            wait = float(os.environ.get("LIGHTHOUSE_TESTS_STEP_WAIT") or STEP_WAIT) if wait is None else wait

            def hung() -> None:
                from . import runfolder
                step.hung = True
                runfolder.kill([(proc.pid, "")])            # (it, and every process under it)
            watchdog = threading.Timer(wait, hung)
            watchdog.daemon = True
            watchdog.start()
            try:
                for raw in iter(proc.stdout.readline, b""):
                    self._seen(raw.decode("utf-8", "replace"), step, failed)
                proc.stdout.close()
                rc = proc.wait()
            finally:
                watchdog.cancel()
            if step.hung:
                self.say(f"\nhung: {name} ran past its {wait / 60:g} min, killed with all it ran")
                failed.append(f"hung: {name}, killed after {wait / 60:g} min")
                rc = rc or 1
            if judged is not None:
                from contextlib import redirect_stdout
                said = io.StringIO()
                with redirect_stdout(said):
                    rc = judged()
                for line in said.getvalue().splitlines(keepends=True):
                    self._seen(line, step, failed)
            step.ok = rc == 0 and not step.hung
            if not step.ok:
                step.failed = failed[:12]
        step.seconds = time.time() - start
        if self.run is not None:                # what the step left running from the run's folder: killed, said
            from . import runfolder
            step.left = self.run.left()
            if step.left:
                runfolder.kill(step.left)
                self.say("\n".join([f"(left running by {name}, killed: {len(step.left)})", *runfolder.said(step.left)]))
        self.steps.append(step)
        if not step.ok and self.first_failure:
            raise _Stop(name)
        return step


class _Stop(Exception):
    pass


#: The platform's own tests' package: a node step running it runs what tests/test_platform_ts.py would run again.
PLATFORM_PACKAGE = "@lighthouse/platform"


def python_extra(jobs: Dict[str, str], want) -> Dict[str, str]:
    """What the Python step is told: that the node step has run the platform's own tests
    (LIGHTHOUSE_TESTS_PLATFORM_SUITE_RAN -- test_platform_ts.py then runs only the files needing what it gives: its home,
    Lighthouse's Python)."""
    ran = "node" in want and PLATFORM_PACKAGE in (jobs.get("node") or "").split()
    return {"LIGHTHOUSE_TESTS_PLATFORM_SUITE_RAN": "1"} if ran else {}


def run_plan(plan: Plan, suites: Optional[List[str]] = None, dry: bool = False, failfast: bool = False,
             engines: Optional[List[str]] = None, first_failure: bool = False,
             runner: Optional[Runner] = None) -> int:
    """Each selected suite's tests, here, one suite after another (one heavy run at a time): the packages' checks, the
    Python suite (a platform a test starts the TypeScript one), the context side's, the repository's checks, the
    browser tests in Chromium (`engines`) in parallel workers, the example app's (app-e2e) in Chromium, the desktop
    app's on macOS (asked for). 1 if any failed."""
    r = runner or Runner(dry=dry, first_failure=first_failure)
    r.first_failure = first_failure
    if not r.dry:                               # the run's own temporary folder (runfolder.py), TMPDIR for all it
        from . import runfolder                 # starts; ended runs' swept first
        r.run = runfolder.Run()
        for folder, left in r.run.swept:
            r.say(f"(swept an ended run's folder, {folder}" + (f"; killed {len(left)} left running)" if left else ")"))
    try:
        try:
            _run_plan(plan, r, suites, failfast, engines)
        except _Stop as stop:
            r.say(f"\nstopped at the first failure: {stop}")
    finally:
        if r.run is not None:
            left, r.run = r.run.end(), None
            if left:
                from . import runfolder
                r.say("\n".join([f"(left running at the run's end, killed: {len(left)})", *runfolder.said(left)]))
    failed = [s.name for s in r.steps if not s.ok]
    leaving = [f"{s.name} ({len(s.left)})" for s in r.steps if s.left]
    if leaving:
        r.say("\nleft running, killed: " + ", ".join(leaving))
    skips = [(s.name, *k) for s in r.steps for k in s.skipped] + [("not run here", *k) for k in r.not_run]
    missing = [k for k in skips if not_run(k[2])]
    for title, these in (("NOT RUN -- checks whose tool is missing here", missing),
                         ("skipped -- not checked", [k for k in skips if not not_run(k[2])])):
        if these:
            r.say(f"\n{title} ({sum(n for _, _, _, n in these)}):")
            for step_name, what, why, n in these:
                r.say(f"- {step_name}: {n} -- {why} ({what})")
    ended = "failed: " + ", ".join(failed) if failed else "all selected suites passed"
    if missing:
        ended += f" -- but {sum(n for _, _, _, n in missing)} checks did not run, their tool missing here (above)"
    r.say("\n" + ended)
    return 1 if failed else 0


def _run_plan(plan: Plan, r: Runner, suites: Optional[List[str]], failfast: bool,
              engines: Optional[List[str]]) -> None:
    import glob
    # the worktree's own venv where there is one: another's (the live checkout's) would run its code in subprocesses
    own = os.path.join(ROOT, ".venv", "bin", "python")
    py = own if os.path.exists(own) else sys.executable
    tests_dir = os.path.join(ROOT, "tests")
    pnpm = ["corepack", "pnpm"]
    env = clean_env(PATH="/opt/homebrew/bin:" + os.environ.get("PATH", ""))
    jobs = plan.jobs()
    want = set(suites or ["python", "context", "node", "checks", "playwright", "app-e2e"])
    ff = ["--failfast"] if failfast else []
    n = {s: len(plan.chosen(s))
         for s in ("python", "context", "node", "checks", "playwright", "desktop-e2e", "app-e2e")}

    def step(name: str, cmd: List[str], cwd: str = ROOT, extra: Optional[Dict[str, str]] = None, count: int = 0,
             judged=None) -> None:
        r.sh(name, cmd, cwd, {**env, **(extra or {})}, count, judged)

    if (jobs["node"] or jobs["desktop"] or jobs["checks"] or jobs["browser"]) and \
            not os.path.isdir(os.path.join(ROOT, "node_modules")):
        step("pnpm install", [*pnpm, "install", "--frozen-lockfile", "--ignore-scripts"])
    if "node" in want and (jobs["node"] or jobs["desktop"]):
        names = jobs["node"].split() + (["@lighthouse/desktop"] if jobs["desktop"] else [])
        filters = [f"--filter={x}" for x in names]
        # (LIGHTHOUSE_PYTHON: the Python a test starts Lighthouse's services on -- db_client.test.ts, the platform tests'
        # database service; --no-bail: every package's run to its end, and said, not those still running killed at the
        # first that fails -- their results lost, and what their tests started left running)
        for script in ("typecheck", "test", "format:check"):
            step(f"node {script}", [*pnpm, "-r", "--no-bail", "--if-present", *filters, script], count=len(names),
                 extra={"LIGHTHOUSE_PYTHON": py})
    if ("playwright" in want and jobs["browser"]) or ("python" in want and jobs["python"]) or \
            ("app-e2e" in want and jobs["app_e2e"]):
        step("build", ["node", "build.mjs"])                # (the page, the apps, the platform a test starts)
    if "python" in want and jobs["python"]:
        step("python", [py, "-m", "selection", "pyrun", *ff, *jobs["python"].split()], tests_dir, count=n["python"],
             extra=python_extra(jobs, want))
    if "context" in want and jobs["context"]:
        step("context", [py, "-m", "selection", "pyrun", *ff, *jobs["context"].split()],
             tests_dir, count=len(jobs["context"].split()))
    if "context" in want and jobs["context_ts"]:
        step("context-ts", ["node", "--test", "--experimental-strip-types", "--no-warnings",
                            *sorted(glob.glob(os.path.join(ROOT, "tests/context/ts/*.test.ts")))], count=1)
    if "checks" in want and jobs["checks"]:
        for name in jobs["checks"].split():
            command = re.sub(r"(^|&& )pnpm ", r"\1corepack pnpm ", plan.tests[f"check:{name}"].run)
            step(f"check {name}", ["sh", "-c", command], ROOT, {"LIGHTHOUSE_PYTHON": py}, count=1)
    if "playwright" in want and jobs["browser"]:
        # scripts/e2e.mjs: what the platforms serve built, then one Playwright run, each worker on a platform of its
        # own. Its one report (playwright-report/e2e.json, chosen.json where projects are named) judged with the
        # quarantine.
        engines_args = [a for e in (engines or ["chromium"]) for a in ("--engine", e)]
        specs = [] if jobs["browser"] == "all" else jobs["browser"].split()
        comp = os.path.join(ROOT, "frontend", "compositor")
        # (screenshots ignored: those checked are Linux's, on CI)
        step("playwright", [*pnpm, "e2e", *engines_args, "--ignore-snapshots", *(["-x"] if failfast else []), *specs],
             comp, {"LIGHTHOUSE_PYTHON": py}, count=n["playwright"],
             judged=lambda: judge(sorted(glob.glob(os.path.join(comp, "playwright-report", "*.json")))))
    if "app-e2e" in want and jobs["app_e2e"]:
        # The example app's browser tests, as an app's repository runs its own (its playwright.config.ts: a platform of
        # the installed Lighthouse, LIGHTHOUSE_PYTHON's, serving its test home with the app installed, at LIGHTHOUSE_E2E_PORT),
        # in Chromium; its report judged with the quarantine (a run before's removed first: one that writes none is
        # judged as missing its report, not by an old one).
        report = os.path.join(NOTEPAD, "playwright-report", "app-e2e.json")
        if not r.dry and os.path.exists(report):
            os.remove(report)
        specs = [] if jobs["app_e2e"] == "all" else jobs["app_e2e"].split()
        step("app-e2e", [*pnpm, "exec", "playwright", "test", "--project", "chromium", "--reporter=list,json",
                         *(["-x"] if failfast else []), *specs], NOTEPAD,
             {"LIGHTHOUSE_PYTHON": py, "LIGHTHOUSE_E2E_PORT": str(free_port()), "PLAYWRIGHT_JSON_OUTPUT_NAME": report},
             count=n["app-e2e"], judged=lambda: judge([report], "App browser tests (tests/apps/notepad)"))
    if plan.chosen("desktop-e2e") and "desktop-e2e" not in want:
        r.say(f"\n(the desktop app's browser tests selected: {n['desktop-e2e']} -- `--suite desktop-e2e` on a Mac runs "
              "them)")
        r.not_run.append(("the desktop app's browser tests", "`--suite desktop-e2e` on a Mac runs them",
                          n["desktop-e2e"]))
    if "desktop-e2e" in want and sys.platform == "darwin" and n["desktop-e2e"]:
        report = os.path.join(ROOT, "frontend", "desktop", "test-results", "selection.json")
        step("desktop-e2e", [*pnpm, "--filter", "@lighthouse/desktop", "e2e", "--reporter=list,json",
                             *[t.run for t in plan.chosen("desktop-e2e")]], ROOT,
             {"PLAYWRIGHT_JSON_OUTPUT_NAME": report, "LIGHTHOUSE_PYTHON": py}, count=n["desktop-e2e"],
             judged=lambda: judge([report], "Desktop browser tests"))
