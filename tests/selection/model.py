"""The map of parts (parts.toml) read, the tests found and each one's parts, and what a change selects.

Standard library alone: CI's plan job runs it on the runner's Python, nothing installed."""

import ast
import fnmatch
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

try:
    import tomllib
except ModuleNotFoundError:                                      # (Python 3.10: CI and the venvs are 3.11 or newer)
    tomllib = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MAP_FILE = os.path.join(HERE, "parts.toml")
QUARANTINE_FILE = os.path.join(ROOT, "tests", "quarantine.toml")

#: Python packages a test or module imports by a top-level name of their own (their folder put on sys.path).
PY_ALIASES = {
    "lighthouse_app": "lighthouse/sdk/lighthouse_app",
    "lighthouse_interface": "lighthouse/sdk/lighthouse_interface",
    "executor": "apps/executor/executor",
}
TS_EXTS = (".ts", ".tsx", ".mts", ".js", ".mjs", ".jsx")
TS_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(\s*|^\s*import\s+|\bexport\s+\*\s+from\s*)["']([^"']+)["']""", re.M)
SUITES = ("python", "context", "node", "checks", "playwright", "desktop-e2e", "app-e2e")


def git(*args: str, root: str = ROOT) -> str:
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=True).stdout


def read_toml(path: str) -> dict:
    with open(path, "rb") as fh:
        return tomllib.loads(fh.read().decode("utf-8"))


class Pattern:
    """A path pattern of the map: "dir/" a folder, a glob (* crosses "/"), or one file."""

    def __init__(self, text: str):
        self.text = text
        self.folder = text.endswith("/")
        self.glob = any(c in text for c in "*?[")
        literal = re.split(r"[*?\[]", text)[0]
        # the most specific wins: one file named over any folder or glob, else the longest literal start
        self.weight = len(literal) + (100_000 if not (self.folder or self.glob) else 0)

    def matches(self, path: str) -> bool:
        if self.folder:
            return path.startswith(self.text)
        if self.glob:
            return fnmatch.fnmatchcase(path, self.text) or (self.text.startswith("**/") and
                                                           fnmatch.fnmatchcase(path, self.text[3:]))
        return path == self.text

    def __repr__(self) -> str:
        return self.text


def best(patterns: Iterable[Tuple[Pattern, str]], path: str) -> Optional[Tuple[Pattern, str]]:
    found = [(p, name) for p, name in patterns if p.matches(path)]
    return max(found, key=lambda pn: pn[0].weight) if found else None


@dataclass
class Test:
    """A test as the plan runs it: a Python module (or one test of it), a package's checks, a browser test file."""
    id: str
    suite: str
    run: str                                       # what its runner is given: a unittest name, a package, a path
    files: Set[str] = field(default_factory=set)   # its own files: a change to one selects it
    parts: Dict[str, str] = field(default_factory=dict)   # part -> why

    def tag(self, part: str, why: str) -> None:
        self.parts.setdefault(part, why)


class Map:
    def __init__(self, root: str = ROOT, data: Optional[dict] = None, files: Optional[List[str]] = None):
        self.root = root
        self.data = data if data is not None else read_toml(os.path.join(root, "tests", "selection", "parts.toml"))
        self.groups: Dict[str, List[str]] = self.data.get("groups", {})
        self.parts: Dict[str, dict] = self.data.get("parts", {})
        self.part_patterns = [(Pattern(p), name) for name, d in self.parts.items() for p in d.get("paths", [])]
        base = self.data.get("base", {})
        self.base_all = [(Pattern(p), "*") for p in base.get("everything", [])]
        self.base_suites = [(Pattern(p), s) for s, ps in base.get("suites", {}).items() for p in ps]
        docs = self.data.get("docs", {})
        self.docs = [(Pattern(p), "docs") for p in docs.get("paths", [])]
        self.docs_checked: Dict[str, List[str]] = docs.get("checked_by", {})
        self.support = [(Pattern(p), i) for i, s in enumerate(self.data.get("support", [])) for p in s["paths"]]
        self._files = files
        self._deps: Optional[Dict[str, Dict[str, str]]] = None
        self._py_cache: Dict[str, Set[str]] = {}
        self._ts_cache: Dict[str, Set[str]] = {}
        self._tests: Optional[Dict[str, Test]] = None

    # ------------------------------------------------------------------ files and parts

    @property
    def files(self) -> List[str]:
        """The repository's files (git's, at the working tree)."""
        if self._files is None:
            # (a new file not yet committed counts: a worker's plan before its commit)
            listed = git("ls-files", "--cached", "--others", "--exclude-standard", root=self.root).splitlines()
            self._files = sorted(f for f in set(listed) if os.path.exists(os.path.join(self.root, f)))
        return self._files

    def expand(self, names: Iterable[str]) -> Set[str]:
        """Part names with each @group replaced by its parts."""
        out: Set[str] = set()
        for n in names:
            if n.startswith("@"):
                out |= self.expand(self.groups[n[1:]])
            else:
                out.add(n)
        return out

    def part_of(self, path: str) -> Optional[str]:
        hit = best(self.part_patterns, path)
        return hit[1] if hit else None

    def part_files(self, part: str) -> List[str]:
        return [f for f in self.files if self.part_of(f) == part]

    # ------------------------------------------------------------------ dependencies

    def declared(self, part: str) -> Set[str]:
        return self.expand(self.parts[part].get("deps", []))

    def py_part_imports(self) -> Dict[str, Dict[str, str]]:
        """part -> {part it imports: an example (file -> module)} -- from every Python file of every part."""
        out: Dict[str, Dict[str, str]] = {}
        for f in self.files:
            if not f.endswith(".py"):
                continue
            src = self.part_of(f)
            if src is None:
                continue
            for target in self.py_imports(f):
                dst = self.part_of(target)
                if dst and dst != src:
                    out.setdefault(src, {}).setdefault(dst, f"{f} imports {target}")
        return out

    def ts_part_imports(self) -> Dict[str, Dict[str, str]]:
        """part -> {part it imports: an example} -- from TypeScript/JavaScript files and packages' package.json."""
        out: Dict[str, Dict[str, str]] = {}
        packages = self.packages()
        for f in self.files:
            src = self.part_of(f)
            if src is None:
                continue
            if f.endswith(TS_EXTS) and not f.endswith(".d.ts"):
                for target in self.ts_imports(f):
                    dst = self.part_of(target)
                    if dst and dst != src:
                        out.setdefault(src, {}).setdefault(dst, f"{f} imports {target}")
            elif os.path.basename(f) == "package.json":
                deps = self.package_json(f)
                for name, version in {**deps.get("dependencies", {}), **deps.get("devDependencies", {})}.items():
                    if str(version).startswith("workspace:") and name in packages:
                        dst = self.part_of(os.path.join(packages[name], "package.json"))
                        if dst and dst != src:
                            out.setdefault(src, {}).setdefault(dst, f"{f} depends on {name}")
        return out

    def deps(self) -> Dict[str, Dict[str, str]]:
        """Dependencies for test selection, with reasons for imports and declarations."""
        if self._deps is None:
            deps: Dict[str, Dict[str, str]] = {name: {} for name in self.parts}
            for name in self.parts:
                for d in self.declared(name):
                    deps[name][d] = "declared"
            for derived in (self.py_part_imports(), self.ts_part_imports()):
                for src, targets in derived.items():
                    for dst, why in targets.items():
                        deps[src].setdefault(dst, why)
            for src, part in self.parts.items():
                for dst in self.expand(part.get("test_deps", [])):
                    deps[src].setdefault(dst, "test-only declaration")
            self._deps = deps
        return self._deps

    def dependents(self, touched: Iterable[str]) -> Dict[str, str]:
        """The parts touched and every part depending on them at any depth: part -> how it is reached."""
        reverse: Dict[str, Set[str]] = {}
        for src, targets in self.deps().items():
            if self.parts[src].get("wires"):        # a composition root: its parts' changes are theirs, not its own
                continue
            for dst in targets:
                reverse.setdefault(dst, set()).add(src)
        out = {p: "changed" for p in touched}
        todo = list(touched)
        while todo:
            p = todo.pop()
            for q in sorted(reverse.get(p, ())):
                if q not in out:
                    out[q] = f"depends on {p}"
                    todo.append(q)
        return out

    # ------------------------------------------------------------------ Python imports

    def py_module_file(self, module: str, extra: Tuple[str, ...] = ()) -> Optional[str]:
        """The file of a dotted module (the longest prefix that is one), the tests' own (tests/ on sys.path) too, and
        those of the folders `extra` (the importing file's own, those it puts on sys.path)."""
        parts = module.split(".")
        for n in range(len(parts), 0, -1):
            head = parts[:n]
            roots = [""]
            if head[0] in PY_ALIASES:
                roots = [PY_ALIASES[head[0]] + "/"]
                head = head[1:]
            roots += ["tests/"] + [e + "/" for e in extra]
            for r in roots:
                base = r + "/".join(head) if head else r.rstrip("/")
                for cand in (base + ".py", base + "/__init__.py"):
                    if os.path.isfile(os.path.join(self.root, cand)):
                        return cand
        return None

    def py_imports(self, path: str) -> Set[str]:
        """The repository's files `path` imports, at any depth in it (an import inside a function counts)."""
        if path in self._py_cache:
            return self._py_cache[path]
        out: Set[str] = set()
        self._py_cache[path] = out
        try:
            with open(os.path.join(self.root, path), encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
        except (OSError, SyntaxError, UnicodeDecodeError):
            return out
        package = os.path.dirname(path).split("/")
        # what it puts on sys.path: sys.path.insert(0, os.path.join(<its folder>, "probe")) -> <its folder>/probe
        extra = [os.path.dirname(path)] if os.path.dirname(path).startswith("tests") else []
        for call in ast.walk(tree):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "insert" \
                    and ast.unparse(call.func.value) == "sys.path":
                words = [c.value for c in ast.walk(call) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
                for w in words[-1:]:
                    for cand in (os.path.join(os.path.dirname(path), w), w):
                        if os.path.isdir(os.path.join(self.root, cand)):
                            extra.append(os.path.normpath(cand))
        for node in ast.walk(tree):
            names: List[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package[:len(package) - (node.level - 1)]
                    head = ".".join(base + ([node.module] if node.module else []))
                else:
                    head = node.module or ""
                names = [f"{head}.{a.name}" for a in node.names]      # (a name not a module: head's own file)
            for name in names:
                f = self.py_module_file(name, tuple(extra))
                if f and f != path:
                    out.add(f)
        return out

    # ------------------------------------------------------------------ TypeScript imports, packages

    def packages(self) -> Dict[str, str]:
        """The workspace's packages: name -> folder."""
        out = {}
        for f in self.files:
            if os.path.basename(f) == "package.json" and "node_modules" not in f:
                name = self.package_json(f).get("name")
                if name:
                    out[name] = os.path.dirname(f)
        return out

    def package_json(self, path: str) -> dict:
        try:
            with open(os.path.join(self.root, path), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def ts_resolve(self, base: str) -> Optional[str]:
        for cand in [base] + [base + e for e in TS_EXTS] + [base + "/index" + e for e in TS_EXTS]:
            if os.path.isfile(os.path.join(self.root, cand)):
                return os.path.normpath(cand)
        if base.endswith(".js"):                                       # TypeScript's own .js for .ts
            return self.ts_resolve(base[:-3])
        return None

    def ts_imports(self, path: str) -> Set[str]:
        if path in self._ts_cache:
            return self._ts_cache[path]
        out: Set[str] = set()
        self._ts_cache[path] = out
        try:
            with open(os.path.join(self.root, path), encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            return out
        packages = self.packages()
        for spec in TS_IMPORT.findall(text):
            if spec.startswith("."):
                f = self.ts_resolve(os.path.normpath(os.path.join(os.path.dirname(path), spec)))
                if f:
                    out.add(f)
            elif spec.startswith("@lighthouse/"):
                name = "/".join(spec.split("/")[:2])
                if name in packages:
                    out.add(os.path.join(packages[name], "package.json"))
        return out

    # ------------------------------------------------------------------ tests

    def tests(self) -> Dict[str, Test]:
        if self._tests is None:
            from .found import find_tests
            self._tests = find_tests(self)
        return self._tests

    def tags(self) -> List[dict]:
        return self.data.get("tag", [])


def matches_any(test_id: str, globs: Iterable[str]) -> bool:
    return any(fnmatch.fnmatchcase(test_id, g) for g in globs)
