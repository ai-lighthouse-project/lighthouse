"""The map's own checks (tests/test_selection.py runs them; `python -m tests.selection check` says them): what is
wrong with parts.toml against the repository as it is -- and with the test modules the map runs: each must import the
suite's guard first."""

import ast
import fnmatch
import os
import sys
from typing import Dict, List

from .model import Map, matches_any
from .found import SPEC_DIRS, python_modules, untagged
from .plan import Selector
from . import quarantine


def unmapped_files(m: Map) -> List[str]:
    """Files that are no part's, no test's, not the shared base's nor docs: each would select every test."""
    s = Selector(m)
    return [f for f in m.files if s.classify(f) == "unmapped"]


def undeclared_imports(m: Map) -> Dict[str, Dict[str, str]]:
    """part -> {part it imports but does not declare: where} (Python)."""
    out: Dict[str, Dict[str, str]] = {}
    for src, targets in m.py_part_imports().items():
        missing = {dst: why for dst, why in targets.items() if dst not in m.declared(src)}
        if missing:
            out[src] = missing
    return out


def unknown_names(m: Map) -> List[str]:
    """Parts named in deps, groups, tags and checks that the map has not; groups named that it has not."""
    wrong = []
    names = set(m.parts)

    def look(where: str, items: List[str]) -> None:
        for n in items:
            if n.startswith("@"):
                if n[1:] not in m.groups:
                    wrong.append(f"{where}: no group {n}")
            elif n not in names:
                wrong.append(f"{where}: no part {n}")

    for p, d in m.parts.items():
        look(f"parts.{p}.deps", d.get("deps", []))
        look(f"parts.{p}.test_deps", d.get("test_deps", []))
    for g, items in m.groups.items():
        look(f"groups.{g}", items)
    for i, t in enumerate(m.tags()):
        look(f"tag {i} ({t.get('why', '')[:40]})", t["parts"])
    for c, d in m.data.get("checks", {}).items():
        look(f"checks.{c}", d.get("parts", []))
    return wrong


def stale_entries(m: Map) -> List[str]:
    """Paths no file matches, tag and support globs no test matches, suite modules that are gone."""
    from .model import Pattern
    wrong = []
    for p, d in m.parts.items():
        for path in d.get("paths", []):
            pat = Pattern(path)
            if not any(pat.matches(f) for f in m.files):
                wrong.append(f"parts.{p}: {path} matches no file")
    tests = m.tests()
    for i, t in enumerate(m.tags()):
        for g in t["tests"]:
            if not any(fnmatch.fnmatchcase(tid, g) for tid in tests):
                wrong.append(f"tag {i}: {g} matches no test")
    for s in m.data.get("support", []):
        for g in s["tests"]:
            if not any(fnmatch.fnmatchcase(tid, g) for tid in tests):
                wrong.append(f"support {s['paths']}: {g} matches no test")
    wrong += [f"unrun: {f} is no file" for f in m.data.get("unrun", {}) if f not in m.files]
    wrong += [f"always: no test {t}" for t in m.data.get("always", {}).get("tests", []) if t not in m.tests()]
    for doc, ids in m.docs_checked.items():
        wrong += [f"docs.checked_by {doc}: no test {i}" for i in ids if i not in tests]
    return wrong


def tests_run_by_nothing(m: Map) -> List[str]:
    """Test files the plan never runs: a browser test outside the known folders, a Python test module in a folder no
    discovery reaches, a unit test file outside any package."""
    tests = m.tests()
    own = {f for t in tests.values() for f in t.files}
    unrun = m.data.get("unrun", {})
    s = Selector(m)
    wrong = []
    for f in m.files:
        if f in own or f in unrun or (f.startswith("tests/") and s.support_tests(f)):
            continue
        name = os.path.basename(f)
        if name.endswith(".spec.ts"):
            wrong.append(f"{f}: a browser test in no folder the plan knows ({', '.join(SPEC_DIRS)})")
        elif f.startswith("tests/") and name.startswith("test") and name.endswith(".py"):
            wrong.append(f"{f}: a test module unittest's discovery does not reach (a folder that is no package)")
        elif ".test." in name and f.endswith((".ts", ".tsx", ".mjs", ".js")) and not f.startswith("build.test"):
            wrong.append(f"{f}: a unit test of no package with a test script")
    return wrong


#: The suite's guard (tests/_suite_home): what moves a test process off the user's own home.
GUARD = "_suite_home"
_STD = set(sys.stdlib_module_names) | {"__future__"}


def _imported(stmt: ast.stmt) -> List[str]:
    """The top-level names a module-level statement imports as the module is imported: its own, or those of the
    statements a try, if, with or loop of the module's top holds (not a function's or class's)."""
    if isinstance(stmt, ast.Import):
        return [a.name.split(".")[0] for a in stmt.names]
    if isinstance(stmt, ast.ImportFrom):
        return [(stmt.module or "").split(".")[0]] if stmt.level == 0 else ["."]
    out: List[str] = []
    if isinstance(stmt, (ast.If, ast.Try, ast.TryStar, ast.With, ast.For, ast.While)):
        inner = [s for f in ("body", "orelse", "finalbody") for s in getattr(stmt, f, [])]
        inner += [s for h in getattr(stmt, "handlers", []) for s in h.body]
        for s in inner:
            out += _imported(s)
    return out


def unguarded(path: str) -> str:
    """Why the test module at `path` would run unguarded ("" if it would not): the suite's guard must be imported at
    its top, before anything outside the standard library -- Lighthouse's code, a helper of tests/, a package -- since
    run on its own (by name, as a script) nothing else of the suite runs before it."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for stmt in tree.body:
        names = _imported(stmt)
        if isinstance(stmt, (ast.Import, ast.ImportFrom)) and GUARD in names:
            return ""
        others = [n for n in names if n not in _STD]
        if others:
            return f"line {stmt.lineno} imports {others[0]} before {GUARD}"
    return f"imports no {GUARD} at its top"


def unguarded_test_modules(m: Map) -> List[str]:
    """Python test modules (tests/, tests/context/) that do not import the suite's guard first: run on their own, they
    would read and write the default home -- the user's."""
    wrong = []
    for f in python_modules(m):
        why = unguarded(os.path.join(m.root, f))
        if why:
            wrong.append(f"{f}: {why} (add `import {GUARD}  # noqa: E402,F401` above it)")
    return wrong


def problems(m: Map) -> Dict[str, List[str]]:
    """Every check's findings, by check (empty lists: all is well)."""
    tests = m.tests()
    return {
        "unmapped files": unmapped_files(m),
        "undeclared imports": [f"{src} -> {dst} ({why})" for src, d in sorted(undeclared_imports(m).items())
                               for dst, why in sorted(d.items())],
        "unknown names": unknown_names(m),
        "stale entries": stale_entries(m),
        "tests with no part": untagged(tests, m.data.get("always", {}).get("tests", [])),
        "tests run by nothing": tests_run_by_nothing(m),
        "quarantine": quarantine.problems(tests),
        "unguarded test modules": unguarded_test_modules(m),
    }
