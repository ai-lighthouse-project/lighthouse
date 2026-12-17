"""What a change selects (DESIGN.md, "Testing"): its files sorted -- docs, the shared base, a test's own, a test helper,
a part's -- the parts touched and every part depending on them, and the tests tagged with any; then each job's list.

    docs                 nothing (but a test reading one: parts.toml's checked_by)
    the shared base      every test; a suite's base (its runner, its config): that suite's
    a test's own file    that test (a tests-only change selects those tests)
    a test helper        the tests importing it, or named for it (parts.toml's [[support]]), or whose files name it
    a test removed       nothing (a test, or a helper no test names, gone)
    a part's file        the part, and every part depending on it
    anything else        every test: a file the map does not know is no file to guess about"""

import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from . import found
from .model import Map, Test, best, git, matches_any

ENGINES_SELECTED = ["chromium"]
ENGINES_FULL = ["chromium", "firefox", "webkit"]


@dataclass
class Plan:
    base: str
    head: str
    full: bool = False
    macos: bool = True                                           # a full run's context tests on macOS too
    files: Dict[str, str] = field(default_factory=dict)          # path -> what it is to the map
    everything: List[str] = field(default_factory=list)          # why every test is selected
    whole: Dict[str, List[str]] = field(default_factory=dict)    # suite -> why all its tests are
    touched: Dict[str, List[str]] = field(default_factory=dict)  # part -> its files changed
    affected: Dict[str, str] = field(default_factory=dict)       # part -> how the change reaches it
    selected: Dict[str, List[str]] = field(default_factory=dict) # test -> why
    tests: Dict[str, Test] = field(default_factory=dict)

    # ------------------------------------------------------------------ the lists

    def chosen(self, suite: str) -> List[Test]:
        """A suite's selected tests, the nearest the change first: a test's own file or a part changed, then those
        reached through one part, two, ... (so a run that stops at its first failure stops soonest)."""
        return sorted((self.tests[t] for t in self.selected if self.tests[t].suite == suite),
                      key=lambda t: (self.distance(t.id), t.id))

    def distance(self, tid: str) -> int:
        """0: its own file, a helper it imports, or a part of its changed; n: a part of its n parts away."""
        why = self.selected.get(tid, [""])[0]
        if self.everything or " depends on " not in why:
            return 0
        return 1 + why.count(" <- ")

    def every(self, suite: str) -> List[Test]:
        return [t for t in self.tests.values() if t.suite == suite]

    def jobs(self) -> Dict[str, str]:
        """Each CI job's inputs (.github/workflows/tests.yml): space-separated lists, empty for a job not to run."""
        py = self.chosen("python")
        ctx = self.chosen("context")
        node = [t.run for t in self.chosen("node")]
        specs = [t.run for t in self.chosen("playwright")]                 # (from frontend/compositor/)
        app_specs = [t.run for t in self.chosen("app-e2e")]                # (from tests/apps/notepad/)
        engines = ENGINES_FULL if self.full else ENGINES_SELECTED
        return {
            "full": "true" if self.full else "false",
            "python": " ".join(t.run for t in py),
            "context": " ".join(t.run for t in ctx if t.id != "ctx:ts"),
            "context_ts": "yes" if any(t.id == "ctx:ts" for t in ctx) else "",
            "context_os": json.dumps(["ubuntu-latest", "macos-latest"] if self.full and self.macos else ["ubuntu-latest"]),
            "node": " ".join(n for n in node if n != "@lighthouse/desktop"),
            "checks": " ".join(t.id.split(":", 1)[1] for t in self.chosen("checks")),
            "frontend": "yes" if [n for n in node if n != "@lighthouse/desktop"] or self.chosen("checks") else "",
            "desktop": "yes" if "@lighthouse/desktop" in node else "",
            # the browser tests on the TypeScript platform: the spec files (or every one: "all") and the engines, as
            # scripts/e2e.mjs takes them (a full run names none: every engine's projects, in one run)
            "browser": ("all" if len(specs) == len(self.every("playwright")) else " ".join(specs)) if specs else "",
            "browser_projects": "" if self.full else " ".join(f"--engine {e}" for e in engines),
            "browser_engines": " ".join(engines),
            # the example app's browser tests (tests/apps/notepad, as an app's repository runs its own), in Chromium
            "app_e2e": ("all" if len(app_specs) == len(self.every("app-e2e")) else " ".join(app_specs))
            if app_specs else "",
        }

    # ------------------------------------------------------------------ what it says

    def counts(self) -> Dict[str, List[int]]:
        out: Dict[str, List[int]] = {}
        for t in self.tests.values():
            n = out.setdefault(t.suite, [0, 0])
            n[1] += 1
            n[0] += t.id in self.selected
        return out

    def to_dict(self) -> dict:
        return {
            "base": self.base, "head": self.head, "full": self.full, "everything": self.everything,
            "whole_suites": self.whole, "files": self.files, "touched": self.touched, "affected": self.affected,
            "counts": self.counts(), "jobs": self.jobs(),
            "tests": {s: [{"id": t.id, "why": self.selected[t.id]} for t in self.chosen(s)]
                      for s in sorted({t.suite for t in self.tests.values()})},
        }

    def summary(self, markdown: bool = False, tests: bool = False) -> str:
        """A short account: what changed, the parts it reaches, and per suite what runs."""
        b = (lambda s: f"**{s}**") if markdown else (lambda s: s)
        lines = [f"{b('Plan')} {self.base[:10] or '(no base)'}..{self.head[:10]}" + (" -- full run" if self.full else "")]
        if self.everything:
            lines.append(f"every test: {'; '.join(self.everything[:5])}" + (" ..." if len(self.everything) > 5 else ""))
        for suite, why in self.whole.items():
            lines.append(f"every {suite} test: {'; '.join(why[:3])}")
        kinds: Dict[str, int] = {}
        for what in self.files.values():
            kinds[what.split(":")[0]] = kinds.get(what.split(":")[0], 0) + 1
        lines.append(f"{len(self.files)} files: " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())))
        if self.touched:
            lines.append("parts changed: " + ", ".join(sorted(self.touched)))
            reached = sorted(set(self.affected) - set(self.touched))
            if reached:
                lines.append(f"parts depending on them ({len(reached)}): " + ", ".join(reached))
        lines.append("")
        for suite, (n, total) in sorted(self.counts().items()):
            lines.append(f"  {suite:12} {n:4} of {total}")
            if tests:
                for t in self.chosen(suite):
                    lines.append(f"      {t.id}  <- {self.selected[t.id][0]}")
        return "\n".join(lines)


def changed_files(base: str, head: str, root: str) -> Dict[str, str]:
    """path -> git's status letter, of base...head (from their merge base), renames as a deletion and an addition."""
    out = {}
    for line in git("diff", "--name-status", "--no-renames", f"{base}...{head}", root=root).splitlines():
        status, _, path = line.partition("\t")
        out[path] = status
    return out


class Selector:
    def __init__(self, m: Optional[Map] = None):
        self.m = m or Map()
        self.tests = self.m.tests()
        self.uses = getattr(self.m, "uses", {})
        self.own: Dict[str, Set[str]] = {}
        for tid, t in self.tests.items():
            for f in t.files:
                self.own.setdefault(f, set()).add(tid)
        self._texts: Dict[str, str] = {}

    # ------------------------------------------------------------------ one file

    def classify(self, path: str) -> str:
        """What `path` is to the map: "docs", "base", "base:<suite>", "test", "support", "part:<name>", "unmapped"."""
        m = self.m
        if path in self.own:
            return "test"
        part = best(m.part_patterns, path)
        if part and part[0].weight >= 100_000:                  # a file a part names: no doc, whatever its name
            return f"part:{part[1]}"
        if best(m.docs, path):
            return "docs"
        if best(m.base_all, path):
            return "base"
        hit = best(m.base_suites, path)
        if hit:
            return f"base:{hit[1]}"
        if path.startswith("tests/") or any(path.startswith(d + "/") for d in found.SPEC_DIRS):
            if not os.path.exists(os.path.join(m.root, path)) and not self.support_tests(path):
                return "removed"                                  # a test or helper gone, that nothing names now
            return "support"
        if part:
            return f"part:{part[1]}"
        return "unmapped"

    def support_tests(self, path: str) -> Dict[str, str]:
        """The tests a test helper's change selects, and why."""
        out: Dict[str, str] = {}
        for tid in self.uses.get(path, ()):
            out[tid] = f"imports {path}"
        for i, s in enumerate(self.m.data.get("support", [])):
            if any(p.matches(path) for p, j in self.m.support if j == i):
                for tid in self.tests:
                    if matches_any(tid, s["tests"]):
                        out.setdefault(tid, f"uses {path} (parts.toml's [[support]])")
        if not out:
            # a file no test imports: the tests whose own files name its folder (tests/apps/notepad/x: "notepad")
            for name in self._names(path):
                pattern = re.compile(r"\b" + re.escape(name) + r"\b")
                for tid, t in self.tests.items():
                    if any(pattern.search(self._text(f)) for f in t.files if f.endswith((".py", ".ts"))):
                        out.setdefault(tid, f"names {name} ({path})")
                if out:
                    break
        return out

    @staticmethod
    def _names(path: str) -> List[str]:
        parts = path.split("/")[1:-1]                            # its folders below tests/, the deepest first
        stem = os.path.splitext(os.path.basename(path))[0]
        return [stem] + [p for p in reversed(parts) if p not in ("e2e", "src", "test")]

    def _text(self, path: str) -> str:
        if path not in self._texts:
            try:
                with open(os.path.join(self.m.root, path), encoding="utf-8") as fh:
                    self._texts[path] = fh.read()
            except (OSError, UnicodeDecodeError):
                self._texts[path] = ""
        return self._texts[path]

    # ------------------------------------------------------------------ a change

    def plan(self, files: List[str], base: str = "", head: str = "", full: bool = False) -> Plan:
        m = self.m
        p = Plan(base, head, full, tests=self.tests)
        direct: Dict[str, List[str]] = {}
        if full:
            p.everything.append("a full run")
        if not base and not full:
            p.everything.append("no base to compare with")
        for path in sorted(files):
            what = self.classify(path)
            p.files[path] = what
            if what == "base":
                p.everything.append(f"{path} (the shared base)")
            elif what.startswith("base:"):
                p.whole.setdefault(what[5:], []).append(path)
            elif what == "unmapped":
                p.everything.append(f"{path} (in no part of the map)")
            elif what == "test":
                for tid in self.own[path]:
                    direct.setdefault(tid, []).append(f"its own file {path} changed")
            elif what == "support":
                found = self.support_tests(path)
                if not found:
                    p.everything.append(f"{path} (a test helper no test names)")
                for tid, why in found.items():
                    direct.setdefault(tid, []).append(why)
            elif what == "docs":
                for g, ids in m.docs_checked.items():
                    if path == g:
                        for tid in ids:
                            direct.setdefault(tid, []).append(f"reads {path}")
            elif what.startswith("part:"):
                p.touched.setdefault(what[5:], []).append(path)
        p.affected = m.dependents(p.touched)
        if any(w not in ("docs", "removed") for w in p.files.values()):   # the repository's rules: any change but docs
            for tid in m.data.get("always", {}).get("tests", []):
                if tid in self.tests:
                    direct.setdefault(tid, []).append("checks the whole repository's rules: run on any change")
        for tid, t in self.tests.items():
            why: List[str] = []
            if p.everything:
                why.append(p.everything[0])
            elif t.suite in p.whole:
                why.append(f"its suite's runner changed: {p.whole[t.suite][0]}")
            why += direct.get(tid, [])
            for part, how in t.parts.items():
                if part in p.affected:
                    via = "" if how.startswith("tagged") else f" ({how})"
                    reached = p.affected[part]
                    why.append(f"{part} {reached}" + (f", {self._chain(p, part)}" if reached != "changed" else "")
                               + via)
                    break
            if why:
                p.selected[tid] = why
        return p

    def _chain(self, p: Plan, part: str) -> str:
        """How a part is reached from what changed: "a <- b <- c" (c changed)."""
        chain = [part]
        while p.affected.get(chain[-1], "changed") != "changed" and len(chain) < 12:
            chain.append(p.affected[chain[-1]].split("depends on ", 1)[1])
        return " <- ".join(chain[1:]) + " changed" if len(chain) > 1 else ""

    def plan_refs(self, base: str, head: str, full: bool = False, macos: bool = True) -> Plan:
        files = list(changed_files(base, head, self.m.root)) if base else []
        plan = self.plan(files, base=_rev(base, self.m.root), head=_rev(head, self.m.root), full=full)
        plan.macos = macos
        return plan


def _rev(ref: str, root: str) -> str:
    if not ref:
        return ""
    try:
        return git("rev-parse", ref, root=root).strip()
    except Exception:
        return ref
