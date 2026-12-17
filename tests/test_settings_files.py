"""The home's settings read in one place (DESIGN.md, "Step 20c": settings read in one place): config.toml and each group's
file opened by the settings package alone (lighthouse/agents/settings/), which imports of Lighthouse only the model;
and every setting read as the readers read it before -- each reader as it was on origin/main before phase 6 (5b94cfc3),
copied here as OLD_*, on the settings as they were (their sections before step 21: settings_before.py), against what
the settings read now on the same settings as step 21's one-time home move rewrites them (settings_before.py's MOVED_*,
its output kept as data; LIGHTHOUSE_HOME_MOVE naming lighthouse-switch's move.py has them made by it and checked) -- on
settings shaped as a home's and on the edge cases: no file, a file that is not TOML (or not UTF-8, or a folder), a
section missing, keys no one reads, a section of the wrong type. The same value, or the same error (its class and
words), each; where they differ, said why (EXPECTED, MOVED_EXPECTED)."""

import ast
import importlib.util
import os
import sys
import tempfile
import tomllib
import unittest
import unittest.mock
from typing import Any, Callable, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context import building as ag_home  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.cli import config as cli_config  # noqa: E402
from lighthouse.agents.settings import agents as agent_settings  # noqa: E402
from lighthouse.agents.settings import context as group_settings  # noqa: E402
from lighthouse.agents.context.sources import found  # noqa: E402
from lighthouse.agents.execution.harnesses import launching  # noqa: E402
from lighthouse.agents.execution.runtime import config as runtime_config  # noqa: E402
from lighthouse.agents.execution.runtime import launch, sessions  # noqa: E402
from lighthouse.agents.organization import members as store_groups  # noqa: E402
from lighthouse.agents.knowledge.agents import home as view_home  # noqa: E402
from lighthouse.core import home as core_home  # noqa: E402
import settings_before  # noqa: E402

SETTINGS = os.path.join("lighthouse", "agents", "settings")
#: The files' names: a module that names one names its path (os.path.join(..., "config.toml")).
NAMES = ("config.toml", "gatherer.toml", "harnesses.toml")
#: Where code names a file of one of those names that is not the home's -- another program's settings, which the rule
#: is not about -- and what it is (the list only shrinks).
NOT_THE_HOMES = {
    # Codex's own settings, <CODEX_HOME>/config.toml (~/.codex): its provider and model, which a launch reads and passes
    os.path.join("lighthouse", "agents", "execution", "harnesses", "codex", "launcher.py"): "Codex's own config.toml, in CODEX_HOME",
}
#: Where code writes a settings file outside the settings package (the list only shrinks): the rename's one-time
#: migration alone -- every other writer is the settings' (the home move's one-time script is outside the repository).
WRITES_ONLY: Dict[str, str] = {
    os.path.join("lighthouse", "cli", "migrate_galaxia.py"): "the one-time migration of a home from before the rename: "
    "standard library alone (run where no Lighthouse is installed), a `policy`'s or `class`'s module and machine_tools "
    "said as now, line by line, with nothing of Lighthouse's running",
}
SCANNED = ("lighthouse", "ag", "application_layer", "apps", "agent_layer")
SKIPPED = ("node_modules", "__pycache__", "build", "dist")


def _modules():
    for top in SCANNED:
        for folder, dirs, names in os.walk(os.path.join(ROOT, top)):
            dirs[:] = [d for d in dirs if d not in SKIPPED]
            for name in names:
                if name.endswith(".py"):
                    path = os.path.join(folder, name)
                    yield path, os.path.relpath(path, ROOT)


def _docstrings(tree) -> set:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                found.add(id(first.value))
    return found


def _named_paths(path: str) -> List[str]:
    """The settings files' names `path`'s code names as a path's last part (not in its docstrings' or messages'
    words): a string that is one, or ends in /one."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    docs = _docstrings(tree)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            for name in NAMES:
                if node.value == name or node.value.endswith("/" + name) or node.value.endswith(os.sep + name):
                    out.append(f"{name} (line {node.lineno})")
    return out


class OnePlaceTest(unittest.TestCase):
    """config.toml, gatherer.toml and harnesses.toml opened by the settings package alone."""

    def test_no_module_but_the_settings_names_the_files(self):
        found = {}
        for path, rel in _modules():
            if rel.startswith(SETTINGS + os.sep) or rel in NOT_THE_HOMES or rel in WRITES_ONLY:
                continue
            named = _named_paths(path)
            if named:
                found[rel] = named
        self.assertEqual(found, {}, "these open the home's settings themselves: ask lighthouse/agents/settings/")

    def test_each_exception_is_still_there(self):
        for rel in (*NOT_THE_HOMES, *WRITES_ONLY):
            self.assertTrue(_named_paths(os.path.join(ROOT, rel)), f"{rel} no longer names one: take it off the list")

    def test_the_settings_open_them_in_one_module(self):
        """Of the package, files.py alone opens a file and parses TOML."""
        for name in sorted(os.listdir(os.path.join(ROOT, SETTINGS))):
            if not name.endswith(".py") or name == "files.py":
                continue
            source = open(os.path.join(ROOT, SETTINGS, name), encoding="utf-8").read()
            tree = ast.parse(source)
            calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            self.assertNotIn("open", calls, name)
            self.assertNotIn("tomllib", source.replace("tomllib.TOMLDecodeError", ""), name)

    def test_the_settings_import_of_lighthouse_the_model_alone(self):
        for name in sorted(os.listdir(os.path.join(ROOT, SETTINGS))):
            if not name.endswith(".py"):
                continue
            tree = ast.parse(open(os.path.join(ROOT, SETTINGS, name), encoding="utf-8").read())
            for node in ast.walk(tree):
                modules = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
                for module in modules:
                    top = module.split(".")[0]
                    self.assertTrue(top in sys.stdlib_module_names or module.startswith("lighthouse.agents.model"),
                                    f"{name} imports {module}")


# ---------------------------------------------------------------- the readers as they were (origin/main 5b94cfc3)


def OLD_trusts_folders(home: str) -> bool:                       # runtime/launch.py
    try:
        with open(os.path.join(home, "config.toml"), "rb") as fh:
            platform = tomllib.load(fh).get("platform")
    except (OSError, ValueError):
        return True
    return not (isinstance(platform, dict) and platform.get("trust_folders") is False)


def OLD_chat_mode(home: str) -> str:                             # runtime/sessions.py (where there are terminals)
    try:
        with open(os.path.join(home, "config.toml"), "rb") as fh:
            platform = tomllib.load(fh).get("platform")
    except (OSError, ValueError):
        return "terminal"
    mode = platform.get("chat") if isinstance(platform, dict) else None
    return mode if mode in sessions.CHAT_MODES else "terminal"


def OLD_available_entries(home: str, names) -> Any:              # runtime/sessions.py's `available`: what it reads
    try:
        with open(os.path.join(home, "config.toml"), "rb") as fh:
            cli = tomllib.load(fh).get("cli")
    except FileNotFoundError:
        cli = None
    except (OSError, ValueError):
        return []
    entries = {name: {} for name in names} if not isinstance(cli, dict) else cli.get("harnesses")
    return {name: entries.get(name) for name in names
            if isinstance(entries, dict) and isinstance(entries.get(name), dict)}


def OLD_entries(home: str) -> Optional[Dict[str, dict]]:         # harnesses/launching.py
    path = os.path.join(home, "config.toml")
    try:
        with open(path, "rb") as fh:
            cli = tomllib.load(fh).get("cli")
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise launching.LaunchError(f"{path}: {exc}") from exc
    if not isinstance(cli, dict):
        return None
    harnesses = cli.get("harnesses") or {}
    if not isinstance(harnesses, dict) or not all(isinstance(e, dict) for e in harnesses.values()):
        raise launching.LaunchError(f"{path}: [cli.harnesses] is not a table of tables")
    return {name: dict(entry) for name, entry in harnesses.items()}


class OLD_cli:
    class ConfigError(Exception):                                # lighthouse/cli/config.py's own, before the one class
        pass


OLD_CliConfigError = OLD_cli.ConfigError


def OLD_cli_read(p: str) -> Dict[str, Any]:                      # lighthouse/cli/config.py's `_read`
    if not os.path.exists(p):
        return {}
    with open(p, "rb") as fh:
        try:
            return tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise OLD_CliConfigError(f"{p}: {exc}") from exc


def OLD_cli_load(p: str) -> Dict[str, Any]:                      # lighthouse/cli/config.py's `load`, its file made already
    cli = OLD_cli_read(p).get("cli") or {}
    if not isinstance(cli, dict):
        raise OLD_CliConfigError(f"{p}: [cli] is not a table")
    harnesses = cli.get("harnesses") or {}
    if not isinstance(harnesses, dict) or not all(isinstance(e, dict) for e in harnesses.values()):
        raise OLD_CliConfigError(f"{p}: [cli.harnesses] is not a table of tables")
    taken = sorted(set(harnesses) & set(cli_config.RESERVED))
    if taken:
        raise OLD_CliConfigError(f"{p}: [cli.harnesses.{taken[0]}]: {', '.join(taken)} is ag's own command "
                                 f"({', '.join(cli_config.RESERVED)}); name the harness otherwise")
    for name, entry in harnesses.items():
        try:
            launching.check_entry(name, entry, p)
        except launching.LaunchError as exc:
            raise OLD_CliConfigError(str(exc)) from None
    return {"defaults": {**cli_config.DEFAULTS, **{k: v for k, v in cli.items() if k in cli_config.DEFAULTS}},
            "harnesses": {name: dict(entry) for name, entry in harnesses.items()}}


def OLD_view(path: str) -> Dict[str, Any]:                       # runtime/config.py's `read` (its env apart)
    import hashlib
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        text = None
    out: Dict[str, Any] = {"path": path, "exists": text is not None, "text": text or "",
                           "version": hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16], "error": "",
                           "env": {}}
    try:
        cfg = tomllib.loads(text or "")
    except tomllib.TOMLDecodeError as exc:
        cfg, out["error"] = {}, str(exc)

    def table(c, key):
        t = c.get(key) if isinstance(c, dict) else None
        return t if isinstance(t, dict) else {}
    pol, pol_ = table(cfg, "policies"), table(cfg, "pollers")
    llm = table(pol, "llm")
    out["llm"] = {"model": str(llm.get("model") or ""), "api_base": str(llm.get("api_base") or llm.get("url") or ""),
                  "key_env": str(llm.get("key_env") or "")}
    out["policies"] = {"default": str(pol.get("default") or ""), "available": sorted(table(pol, "available"))}
    pollers = pol_.get("default")
    out["pollers"] = {"default": [str(p) for p in pollers] if isinstance(pollers, list) else [],
                      "available": sorted(table(pol_, "available"))}
    cli = table(cfg, "cli")
    out["cli"] = {"gatherer": str(cli.get("gatherer") or ""),
                  "harnesses": {name: {k: v for k, v in entry.items() if isinstance(v, (str, int, float, bool, list))}
                                for name, entry in table(cli, "harnesses").items() if isinstance(entry, dict)}}
    return out


class OLD_Home:                                                  # lighthouse/agents/context/home's Home: its reads
    def __init__(self, root):
        self.root, self.config_path = root, os.path.join(root, "config.toml")

    def config(self):
        if not os.path.exists(self.config_path):
            ag_home.write_whole(self.config_path, settings_before.OLD_TEMPLATE)
        with open(self.config_path, "rb") as fh:
            try:
                return tomllib.load(fh)
            except tomllib.TOMLDecodeError as exc:
                raise ag_home.ConfigError(f"{self.config_path}: {exc}") from exc

    def _section(self, kind):
        section = self.config().get(kind) or {}
        if not isinstance(section, dict):
            raise ag_home.ConfigError(f"[{kind}] is not a table")
        return section

    def _available(self, kind):
        available = self._section(kind).get("available") or {}
        if not isinstance(available, dict):
            raise ag_home.ConfigError(f"[{kind}.available] is not a table")
        return available

    def _llm_config(self):
        return self._section("policies").get("llm") or {}

    @staticmethod
    def _where(entry, what):
        cls, file, module = entry.get("class"), entry.get("file"), entry.get("module")
        if not isinstance(cls, str) or not cls:
            raise ag_home.ConfigError(f"{what} names no `class`")
        if not file and not module:
            module, _, cls = cls.partition(":")
            if not cls:
                raise ag_home.ConfigError(f"{what}: `class` is \"module:Class\" (or give `file`/`module`)")
        return file, module, cls

    def policies(self):
        found = {}
        for name, entry in self._available("policies").items():
            if not isinstance(entry, dict):
                raise ag_home.ConfigError(f"[policies.available.{name}] is not a table")
            if "pollers" in entry:
                raise ag_home.ConfigError(f"[policies.available.{name}] names pollers: a policy has none; "
                                          f"a gatherer's are [pollers] default, --poller, or its gatherer.toml")
            file, module, cls = self._where(entry, f"[policies.available.{name}]")
            found[name] = (name, file, module, cls, dict(entry.get("options") or {}))
        return found

    def pollers(self):
        found = {}
        for name, entry in self._available("pollers").items():
            if not isinstance(entry, dict):
                raise ag_home.ConfigError(f"[pollers.available.{name}] is not a table")
            found[name] = (name, entry.get("file"), entry.get("module"), entry.get("class"),
                           dict(entry.get("args") or {}))
        return found

    def default_pollers(self):
        names = self._section("pollers").get("default") or []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ag_home.ConfigError("[pollers] default is not a list of poller names")
        return list(names)

    def default_policy(self):
        return str(self._section("policies").get("default") or "proactive_context_manager")

    def model(self):
        return os.environ.get("LIGHTHOUSE_LLM_MODEL") or str(self._llm_config().get("model") or "")

    def api_base(self):
        cfg = self._llm_config()
        return ag_home.Home.api_base_of(os.environ.get("LIGHTHOUSE_LLM_URL") or cfg.get("api_base") or cfg.get("url"))

    def llm_settings(self):
        cfg = self._llm_config()
        return (str(cfg.get("key_env") or ("LITELLM_KEY" if cfg.get("url") else "")), bool(cfg.get("class")),
                bool(cfg.get("log_prompts")), {k: v for k, v in cfg.items() if k not in ag_home.LLM_KEYS})

    def group(self, group):
        path = os.path.join(paths.group_dir(group), "gatherer.toml")
        if not os.path.exists(path):
            raise ag_home.ConfigError(f"gatherer {group}: no {path}")
        with open(path, "rb") as fh:
            try:
                data = tomllib.load(fh)
            except tomllib.TOMLDecodeError as exc:
                raise ag_home.ConfigError(f"{path}: {exc}") from exc
        return (group, str(data.get("policy") or self.default_policy()), list(data.get("pollers") or []),
                dict(data.get("options") or {}), path)


def OLD_group_config(folder: str):                               # context/sources/found.py
    path = os.path.join(folder, "gatherer.toml")
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, tomllib.TOMLDecodeError):
        return {}


def OLD_on_in(config, sources):
    config = config if config is not None else {"pollers": ["(a new group's)"]}
    chosen = config.get("context_sources")
    if isinstance(chosen, list):
        return [n for n in sorted(sources) if n in chosen]
    pollers = config.get("pollers")
    if not (isinstance(pollers, list) and pollers):
        return []
    return [n for n in sorted(sources) if sources[n].default]


def OLD_view_policy(folder: str):                                # knowledge/agents/home.py's `_policy`: a scan of its lines
    try:
        with open(os.path.join(folder, "gatherer.toml"), encoding="utf-8") as fh:
            for line in fh:
                if line.strip().startswith("policy"):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


def OLD_view_made(folder: str):
    try:
        return os.path.getmtime(os.path.join(folder, "gatherer.toml"))
    except OSError:
        return None


# ---------------------------------------------------------------- the settings, as a home has them and at their edges

#: config.toml as a home has it: the context's catalog as ag's home writes it, ag's [cli] with every harness as ag
#: writes it, a harness of the user's own, [platform] -- and keys and a section no one reads.
def _home_config() -> str:
    return (settings_before.OLD_TEMPLATE.replace('model = ""', 'model = "gemini/gemini-3.8-flash"\napi_base = "http://127.0.0.1:4011/v1/responses"\nkey_env = "THE_KEY"\nclaude_command = "claude"')
            + settings_before.OLD_CLI_TEMPLATE
            + '\n[cli.harnesses.mine]\nclass = "plugins/mine.py:Mine"\ncommand = "mine"\nenv = { MINE_KEY = "x" }\n'
            + '\n[platform]\nchat = "headless"\ntrust_folders = false\nunread = 1\n\n[mystery]\nwhat = "no one reads it"\n')


#: config.toml's cases: a name, its text (None: no file; bytes: as written; FOLDER: a folder in its place).
FOLDER = object()
CONFIGS = {
    "home": _home_config,
    "no file": lambda: None,
    "empty": lambda: "",
    "not TOML": lambda: "[policies\ndefault = = 1\n",
    "not UTF-8": lambda: b"[platform]\nchat = \"\xff\xfe\"\n",
    "a folder": lambda: FOLDER,
    "the template alone": lambda: settings_before.OLD_TEMPLATE,
    "[cli] alone": lambda: '[cli]\ngatherer = "work"\n',
    "no [cli.harnesses]": lambda: '[cli]\ngatherer = "."\n[platform]\nchat = "terminal"\n',
    "unknown keys": lambda: ('[policies]\ndefault = "p"\nwho = 1\n[policies.available.p]\nclass = "m:P"\nextra = 2\n'
                             '[cli]\ngatherer = "g"\nother = true\n[cli.harnesses.claude]\ncommand = ["claude"]\n'
                             'unknown = "x"\n[platform]\nchat = "nonsense"\n'),
    "wrong types": lambda: ('platform = "x"\npollers = 3\n[policies]\ndefault = 5\nllm = "x"\n[cli]\nharnesses = "x"\n'),
    "wrong types 2": lambda: ('[policies]\navailable = 3\n[pollers]\ndefault = "f"\n[cli.harnesses]\nclaude = 1\n'
                              '[platform]\ntrust_folders = "no"\nchat = 5\n'),
    "a harness named a command": lambda: '[cli.harnesses.stop]\ncommand = "x"\n',
    "a launcher named": lambda: '[cli.harnesses.claude]\nlauncher = "ag.x:Y"\n',
    "a policy with pollers": lambda: '[policies.available.p]\nclass = "m:P"\npollers = []\n',
    "a policy with no class": lambda: '[policies.available.p]\nfile = "p.py"\n',
    "a class not module:Class": lambda: '[policies.available.p]\nclass = "P"\n',
    "a poller not a table": lambda: '[pollers.available]\nf = 1\n',
    "[pollers] default not names": lambda: '[pollers]\ndefault = [1]\n',
    "an url, no key_env": lambda: '[policies.llm]\nmodel = "x/y"\nurl = "http://h/v1/responses/"\nclass = "m:L"\nlog_prompts = true\n',
}


def _move_script():
    """lighthouse-switch's home move (move.py), where LIGHTHOUSE_HOME_MOVE names it: its rewrites, not the data kept of them."""
    path = os.environ.get("LIGHTHOUSE_HOME_MOVE")
    if not path:
        return None
    spec = importlib.util.spec_from_file_location("home_move", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MOVE = _move_script()


def _moved(text, rewrite: str, kept: dict, case: str):
    """`text` as the home move rewrites it: its script's (MOVE) where it is named, checked against what is kept of it
    (settings_before.py), else what is kept. None, FOLDER: as they are; bytes: the move reads only UTF-8 (move.py
    refuses a home whose settings are not, before it changes anything) -- kept as written."""
    if text is None or text is FOLDER or isinstance(text, bytes):
        return kept.get(case, text) if isinstance(text, bytes) else text
    if MOVE is not None:
        made = getattr(MOVE, rewrite)(text)
        if kept.get(case) != made:
            raise AssertionError(f"{case}: move.py's {rewrite} differs from settings_before.py's: write it there again")
        return made
    return kept[case]


def moved_config(case: str):
    return _moved(CONFIGS[case](), "rewrite_config", settings_before.MOVED_CONFIGS, case)


def moved_group(case: str):
    return _moved(GROUPS[case](), "rewrite_group", settings_before.MOVED_GROUPS, case)


def _write(path: str, text) -> None:
    if text is None:
        return
    if text is FOLDER:
        os.makedirs(path)
        return
    with open(path, "wb") as fh:
        fh.write(text if isinstance(text, bytes) else text.encode("utf-8"))


def _result(fn: Callable[[], Any]) -> Any:
    """What `fn` returns, or the error it raises as (its class's name, its words)."""
    try:
        return ("value", fn())
    except Exception as exc:  # noqa: BLE001 - the error is the result
        return ("error", type(exc).__name__, str(exc))


def _norm(value: Any, home: str) -> Any:
    """`value` with the home's path said as <home>, at any depth."""
    if isinstance(value, str):
        return value.replace(home, "<home>")
    if isinstance(value, (list, tuple)):
        return type(value)(_norm(v, home) for v in value)
    if isinstance(value, dict):
        return {_norm(k, home): _norm(v, home) for k, v in value.items()}
    return value


# ---------------------------------------------------------------- what step 21 renames (3.11), as the old readers say it

#: The sections' names, old -> new (the home move's), longest first.
SECTION_NAMES = (("cli.harnesses", "harnesses"), ("policies.available", "context.policies"),
                 ("policies.llm", "context.model"), ("policies", "context"), ("cli", "start"), ("platform", "agents"))
MODULE_NAMES = (("ag.ag_policies", "lighthouse.agents.context.policies"), ("ag.ag_tools.llm", "lighthouse.agents.context.models"))
BUILT_IN = group_settings.BUILT_IN


#: The command's words, old -> new (its text since step 21's release: group for gatherer, lighthouse for ag).
WORDS = (("is ag's own command", "is a lighthouse command"), ("the Gatherer's model ", "the context model "),
         ("A gatherer keeps its policy", "A group keeps its policy"))


def renamed_words(value):
    """An old reader's result with what it names in step 21's names: its sections' (in its words: `[cli.harnesses.x]`),
    the modules', a group's file's path (groups/<g>/gatherer.toml -> groups/<g>.toml), the command's words (WORDS; a
    group named "gatherer <g>" in its messages) -- at any depth."""
    import re as _re
    if isinstance(value, str):
        for old, new in SECTION_NAMES:
            value = _re.sub(r"\[" + _re.escape(old) + r"(?=[.\]])", "[" + new, value)
        for old, new in MODULE_NAMES:
            value = value.replace(old, new)
        for old, new in WORDS:
            value = value.replace(old, new)
        value = _re.sub(r"^gatherer (\S+)(: | was read with policy )", r"group \1\2", value)
        return _re.sub(r"groups/([^/]+)/gatherer\.toml", r"groups/\1.toml", value)
    if isinstance(value, (list, tuple)):
        return type(value)(renamed_words(v) for v in value)
    if isinstance(value, dict):
        return {renamed_words(k): renamed_words(v) for k, v in value.items()}
    return value


def sources_for(pollers) -> list:
    """A list of pollers as the context sources the move puts in its place (move.py's SOURCE_FOR_POLLERS)."""
    return ["file_activity"] if pollers else []


#: The context sources there are (AgentAPI's config's `available`, those found): none since step 40, as Lighthouse comes
#: with none -- a file naming one not found names it still, and it is on in no group.
SOURCES_THERE: list = []


def moved_sources(view) -> list:
    """AgentAPI's config's default context sources as the new reader says them, of the old reader's (`view`): the
    sources the move wrote into [groups] where the old file had [pollers]; else none, as a new group gets since step 40
    (DEFAULT_SOURCES)."""
    import re
    had = re.search(r"^\s*\[pollers\]", view.get("text") or "", re.M)
    return sources_for(view["pollers"]["default"]) if had else []


def renamed_config(cfg) -> dict:
    """config.toml's parse as the move rewrites the file: its sections renamed, [policies] default -> [context] policy,
    [cli] gatherer -> [start] group, the built-in policy's class dropped, [pollers] -> [groups] context_sources."""
    if not isinstance(cfg, dict):
        return cfg
    out = {k: v for k, v in cfg.items() if k not in ("policies", "pollers", "cli", "platform")}
    pol, cli = cfg.get("policies"), cfg.get("cli")
    if "policies" in cfg:
        ctx = dict(pol) if isinstance(pol, dict) else pol
        if isinstance(ctx, dict):
            if "default" in ctx:
                ctx["policy"] = ctx.pop("default")
            if "llm" in ctx:
                ctx["model"] = ctx.pop("llm")
            if "available" in ctx:
                av = ctx.pop("available")
                if isinstance(av, dict):
                    av = {n: ({k: v for k, v in e.items() if k != "class"} if n in BUILT_IN and isinstance(e, dict)
                              else e) for n, e in av.items()}
                    av = {n: e for n, e in av.items() if not (n in BUILT_IN and e == {})}   # its class alone: none
                if av != {}:
                    ctx["policies"] = renamed_words(av)
        out["context"] = ctx
    if "pollers" in cfg:
        p = cfg["pollers"]
        if isinstance(p, dict):
            out["groups"] = {"context_sources": sources_for(p.get("default"))}
        else:
            out["pollers"] = p
    elif "groups" not in cfg:
        out["groups"] = {"context_sources": []}                 # no [pollers]: a new group had none
    if "cli" in cfg:
        if isinstance(cli, dict):
            start = {("group" if k == "gatherer" else k): v for k, v in cli.items() if k != "harnesses"}
            if start:
                out["start"] = start
            if "harnesses" in cli:
                out["harnesses"] = cli["harnesses"]
        else:
            out["start"] = cli
    if "platform" in cfg:
        out["agents"] = cfg["platform"]
    return out


#: How each setting's old value is said in step 21's names (`renamed_words` for every one, after these).
RENAMED = {
    "ag's home's config": lambda v: renamed_config(v),
    "ag's home's pollers": lambda v: {},                                    # none since step 21: context sources
    "ag's home's default_pollers": lambda v: sources_for(v),              # (no [pollers]: [groups] says none)
    "ag's home's policies": lambda v: {**{n: (n, None, m, c, {}) for n, (m, c) in BUILT_IN.items()},
                                       **{n: (n, f, mod, c, {**o}) for n, (n, f, mod, c, o) in v.items()}},
    "ag's group": lambda v: (v[0], v[1], sources_for(v[2]), v[3], v[4]),   # its pollers as its context sources
    "AgentAPI's config": lambda v: {**{k: x for k, x in v.items() if k not in ("text", "version")},
                                    "cli": {"gatherer": v["cli"]["gatherer"], "harness": "",  # (step 25: [start] harness,
                                            "harnesses": v["cli"]["harnesses"]},              # none in the old)
                                    "pollers": {"default": moved_sources(v),
                                                "available": SOURCES_THERE},
                                    "policies": {"default": v["policies"]["default"],
                                                 "available": sorted(set(BUILT_IN) | set(v["policies"]["available"]))}},
}


def said_now(what: str, got):
    """An old reader's result (`_result`'s), as step 21 names what it says."""
    if got[0] == "value" and what in RENAMED:
        try:
            got = ("value", RENAMED[what](got[1]))
        except (KeyError, TypeError, AttributeError, ValueError):
            pass
    return renamed_words(got)


def said_new(what: str, got):
    """A new reader's result, compared as its old one is (`said_now`): AgentAPI's config without its file's text."""
    if got[0] == "value" and what == "AgentAPI's config":
        return ("value", {k: x for k, x in got[1].items() if k not in ("text", "version")})
    return got


class EveryConfigSettingTest(unittest.TestCase):
    """Each reader of config.toml, old against new, on every case."""

    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for var in ("LIGHTHOUSE_LLM_MODEL", "LIGHTHOUSE_LLM_URL", "LIGHTHOUSE_LLM_KEY"):
            os.environ.pop(var, None)

    def tearDown(self):
        self.tmp.cleanup()

    def home(self, case: str, which: str) -> str:
        root = tempfile.mkdtemp(prefix=case.replace(" ", "_") + "." + which + ".", dir=self.tmp.name)
        _write(os.path.join(root, "config.toml"), CONFIGS[case]() if which == "old" else moved_config(case))
        return root

    def check(self, what, old, new):
        """Each case's file in two homes -- a reader may write one (ag's home makes it where there is none) -- and what
        the old and the new reader come to there, the same."""
        for case in CONFIGS:
            with self.subTest(case=case, setting=what):
                a, b = self.home(case, "old"), self.home(case, "new")
                o = said_now(what, _norm(_result(lambda: old(a)), a))
                n = said_new(what, _norm(_result(lambda: new(b)), b))
                if (what, case) in MOVED_EXPECTED:
                    self.assertNotEqual(n, o, f"{what}, {case}: now the same -- take it off MOVED_EXPECTED")
                    continue
                self.assertEqual(n, o)

    def test_trust_folders(self):
        self.check("[platform] trust_folders", OLD_trusts_folders,
                   lambda h: _with_home(h, launch.trusts_folders))

    def test_chat(self):
        self.check("[platform] chat", OLD_chat_mode,
                   lambda h: _with_home(h, lambda: _patched(sessions, "TERMINALS", True, sessions.chat_mode)))

    def test_the_harnesses_a_start_offers(self):
        names = ("claude", "codex", "antigravity", "pi", "opencode")
        self.check("[cli.harnesses] (sessions' available)", lambda h: OLD_available_entries(h, names),
                   lambda h: _listed(h, names))

    def test_the_harnesses_a_launch_reads(self):
        self.check("[cli.harnesses] (launching's entries)", OLD_entries, launching.entries)

    def test_ag_s_own_settings(self):
        self.check("[cli] and its harnesses (ag's load)",
                   lambda h: _built_ins_where_none(OLD_cli_load(os.path.join(h, "config.toml"))),
                   lambda h: _patched(cli_config, "ensure", lambda: os.path.join(h, "config.toml"), cli_config.load))

    def test_ag_adds_its_cli_where_there_is_none(self):
        self.check("[cli] written", lambda h: "cli" not in OLD_cli_read(os.path.join(h, "config.toml")),
                   lambda h: not agent_settings.cli_written(os.path.join(h, "config.toml")))

    def test_agent_api_s_config(self):
        self.check("AgentAPI's config", lambda h: OLD_view(os.path.join(h, "config.toml")),
                   lambda h: _with_home(h, runtime_config.read))

    def test_the_context_s_settings(self):
        for what in ("config", "policies", "pollers", "default_policy", "default_pollers", "model", "api_base",
                     "llm_settings"):
            self.check(f"ag's home's {what}", lambda h, w=what: getattr(OLD_Home(h), w)(),
                       lambda h, w=what: _new_home(h, w))


def _built_ins_where_none(got: Dict[str, Any]) -> Dict[str, Any]:
    """What was read before, under the one rule added since: a file that names no harness reads as the built-in ones,
    with their defaults (config.py's `load`), so every `lighthouse <harness>` is there."""
    from lighthouse.agents.execution import harnesses
    if got["harnesses"]:
        return got
    return {**got, "harnesses": {h.name: dict(h.defaults) for h in harnesses.HARNESSES.values()}}


def _with_home(h: str, fn):
    with unittest.mock.patch.multiple(core_home, HOME=h, LIGHTHOUSE=h):
        return fn()


def _patched(obj, name, value, fn):
    with unittest.mock.patch.object(obj, name, value):
        return fn()


def _listed(h, names):
    got = agent_settings.listed(h, names)
    return [] if got is None else {n: dict(s.entry) for n, s in got.items()}


def _new_home(h, what):
    home = ag_home.Home(h)
    if what == "policies":
        return {n: (s.name, s.file, s.module, s.cls, s.options) for n, s in home.policies().items()}
    if what == "pollers":
        return {n: (s.name, s.file, s.module, s.cls, s.args) for n, s in home.pollers().items()}
    if what == "llm_settings":
        m = home.model_settings()
        return (m.key_env, m.own_class, m.log_prompts, m.offered)
    return getattr(home, what)()


# ---------------------------------------------------------------- a group's gatherer.toml

GROUPS = {
    "as ag writes it": lambda: settings_before.OLD_GROUP_AS_WRITTEN,
    "no file": lambda: None,
    "empty": lambda: "",
    "not TOML": lambda: "policy = \n[options\n",
    "not UTF-8": lambda: b'policy = "\xff"\n',
    "a folder": lambda: FOLDER,
    "context sources": lambda: 'policy = "p"\ncontext_sources = ["files_changed"]\npollers = []\n',
    "no sources": lambda: 'policy = "p"\ncontext_sources = []\n',
    "no pollers": lambda: 'policy = "p"\npollers = []\n',
    "nothing said of pollers": lambda: 'policy = "p"\n',
    "unknown keys": lambda: 'policy = "p"\nwho = 1\n[options]\nx = 1\n[mystery]\ny = 2\n',
    "no policy": lambda: 'pollers = ["file_changes"]\n',
    "wrong types": lambda: 'policy = 5\ncontext_sources = "files_changed"\npollers = ["a"]\noptions = 3\n',
    "pollers a word": lambda: 'policy = "p"\npollers = "fc"\n',
}
#: Where the new read differs from the old, and why: the view's group policy was a scan of the file's lines (the
#: inventory's "one of them scanning lines"), now the settings' parse -- the same on a file ag wrote, and wherever
#: the policy is a plain quoted word (every group of the live home's copy); it differed where the scan misread.
#: Where the old setting, said in step 21's names, still differs from the new, and why: settings no reader could use,
#: which the home move's line-by-line rewrite cannot carry as written (a section written as a key, `policies.llm =
#: "x"`; [pollers] not a table, or its default not a list of names -- [pollers] goes whole, its error with it), and
#: words that changed.
_MALFORMED = "a malformed file: what no reader could use before, the move rewrites by its sections' headers alone"
MOVED_EXPECTED: Dict[tuple, str] = {
    **{(setting, "wrong types"): _MALFORMED for setting in (
        "[cli] and its harnesses (ag's load)", "ag's home's config", "ag's home's pollers", "ag's home's default_pollers",
        "ag's home's model", "ag's home's api_base", "ag's home's llm_settings", "[cli.harnesses] (launching's entries)",
        "the context sources on", "the context sources on (found's group_config)")},
    **{(setting, "wrong types 2"): _MALFORMED for setting in (
        "AgentAPI's config", "ag's home's config", "ag's home's policies", "ag's home's default_pollers")},
    ("ag's home's pollers", "a poller not a table"): "no pollers since step 21: a catalog's error goes with it",
    ("ag's home's default_pollers", "[pollers] default not names"): "[pollers] goes whole: its error with it",
    ("ag's home's policies", "a policy with pollers"): "the refusal's words: a group's context sources, not pollers",
    ("ag's group", "context sources"): "a file listing its context sources: they are the group's (the old reader's "
                                       "tuple named its pollers, which said nothing then)",
    ("ag's group", "pollers a word"): "a group's pollers not a list: no reader took it as one; the move leaves the line",
    **{(setting, "no file"): "a new home's template names no context source since step 40: the poller the old one "
                             "named became File activity, which Lighthouse no longer comes with"
       for setting in ("ag's home's config", "ag's home's default_pollers")},
}
EXPECTED = {
    ("view's policy", "not TOML"): "a file that is not TOML names no policy (the scan read 'policy = ' as '')",
    ("view's policy", "not UTF-8"): "a file that is not UTF-8 names no policy (the scan raised UnicodeDecodeError: the "
                                   "home read failed)",
}


class EveryGroupSettingTest(unittest.TestCase):
    """Each reader of a group's gatherer.toml, old against new, on every case."""

    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fresh()

    def fresh(self):
        """Two homes of their own for each check: ag's as it was (old_root: its config.toml the template, a group's
        settings its folder's gatherer.toml) and step 21's (root: config.toml the template, a group's settings
        groups/<name>.toml, as the home move left it)."""
        top = tempfile.mkdtemp(dir=self.tmp.name)
        self.old_root, self.root = os.path.join(top, "ag"), os.path.join(top, "lighthouse")
        for root, template in ((self.old_root, settings_before.OLD_TEMPLATE), (self.root, ag_home.TEMPLATE)):
            os.makedirs(os.path.join(root, "groups"))
            _write(os.path.join(root, "config.toml"), template)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, what, old, new):
        self.fresh()
        for case, text in GROUPS.items():
            with self.subTest(case=case, setting=what):
                name = case.replace(" ", "_")
                folder = os.path.join(self.old_root, "groups", name)
                os.makedirs(folder, exist_ok=True)
                _write(os.path.join(folder, "gatherer.toml"), text())
                moved = os.path.join(self.root, "groups", name)                 # (its file: <name>.toml)
                _write(moved + ".toml", moved_group(case))
                if os.path.exists(os.path.join(folder, "gatherer.toml")):    # its times kept, as the move keeps them
                    st = os.stat(os.path.join(folder, "gatherer.toml"))
                    os.utime(moved + ".toml", ns=(st.st_atime_ns, st.st_mtime_ns))
                with paths.at(self.old_root):
                    o = _result(lambda: old(name, folder))
                with paths.at(self.root):
                    n = _result(lambda: new(name, moved))
                o, n = said_now(what, _norm(o, self.old_root)), _norm(n, self.root)
                if (what, case) in MOVED_EXPECTED:
                    self.assertNotEqual(n, o, f"{what}, {case}: now the same -- take it off MOVED_EXPECTED")
                    continue
                if (what, case) in EXPECTED:
                    self.assertNotEqual(n, o, f"{what}, {case}: now the same -- take it off EXPECTED")
                    continue
                self.assertEqual(n, o)

    def test_ag_s_home(self):
        def new(name, folder):
            g = ag_home.Home(self.root).group(name, create=False)
            return (g.name, g.policy, list(g.context_sources or []), g.options, g.path)
        self.check("ag's group", lambda name, folder: OLD_Home(self.old_root).group(name), new)

    def test_the_context_sources_on(self):
        class S:
            def __init__(self, default):
                self.default = default
        sources = {"file_activity": S(True), "other": S(False)}     # (the first-party one on by default, and another)
        self.check("the context sources on", lambda name, folder: OLD_on_in(OLD_group_config(folder), sources),
                   lambda name, folder: found.on_in(group_settings.group_read(folder), sources))

    def test_the_context_sources_on_by_the_group_s_name(self):
        class S:
            default = True
        self.check("the context sources on (found's group_config)",
                   lambda name, folder: OLD_on_in(OLD_group_config(folder), {"file_activity": S()}),
                   lambda name, folder: found.on_in(found.group_config(name), {"file_activity": S()}))

    def test_the_view_s_policy(self):
        self.check("view's policy", lambda name, folder: OLD_view_policy(folder),
                   lambda name, folder: _patched(core_home, "group_dir", lambda g: folder,
                                                 lambda: view_home._policy(name)))

    def test_the_view_s_policy_follows_its_file(self):
        """Kept by the file's version, the view's group policy shows a change at once: rewritten in place, the same
        size, replaced whole, removed."""
        folder = os.path.join(self.root, "groups", "follows")
        path = folder + ".toml"                                            # (its file: groups/<name>.toml)
        seen = []
        for text in ('policy = "a"\n', 'policy = "b"\n', None, 'policy = "cc"\n', ""):
            if text is None:
                group_settings.files.write_whole(path, 'policy = "d"\n')
            else:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            seen.append(group_settings.group_policy_named(folder))
        os.remove(path)
        seen.append(group_settings.group_policy_named(folder))
        self.assertEqual(seen, ["a", "b", "d", "cc", None, None])

    def test_the_view_s_made(self):
        self.check("view's made", lambda name, folder: OLD_view_made(folder),
                   lambda name, folder: _patched(core_home, "group_dir", lambda g: folder,
                                                 lambda: view_home._made(name)))

    def test_which_groups_exist(self):
        self.check("a group's existence", lambda name, folder: os.path.exists(os.path.join(folder, "gatherer.toml")),
                   lambda name, folder: group_settings.group_exists(folder))
        self.check("a group's file (ag's list)", lambda name, folder: os.path.isfile(os.path.join(folder, "gatherer.toml")),
                   lambda name, folder: group_settings.group_is_file(folder))

    def test_the_store_lists_them(self):
        with unittest.mock.patch.object(core_home, "groups_dir", lambda: os.path.join(self.root, "groups")), \
                unittest.mock.patch.object(store_groups.merges, "stored", lambda: []):
            for case in GROUPS:                                           # as the move leaves them: <name>.toml
                _write(os.path.join(self.root, "groups", case.replace(" ", "_") + ".toml"), moved_group(case))
            os.makedirs(os.path.join(self.root, "groups", "a_folder_alone"))     # nothing of a group's
            open(os.path.join(self.root, "log.db"), "w").close()
            old = sorted(case.replace(" ", "_") for case in GROUPS if GROUPS[case]() is not None)   # each that had a file
            self.assertEqual(store_groups.group_names(), old)


class WritesTest(unittest.TestCase):
    """What the writers write, as before: a group's file as ag makes it, copied on a split, [policies.llm] set."""

    def test_a_group_s_file_and_its_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a"), os.path.join(tmp, "b")
            os.makedirs(a), os.makedirs(b)
            cfg = group_settings.GroupSettings("a", "p", [], {"x": 1, "y": "z"}, a + ".toml", context_sources=["f"])
            group_settings.write_group(cfg)
            text = open(a + ".toml", encoding="utf-8").read()                    # groups/<name>.toml (step 21)
            self.assertEqual(text, "# The group a: its policy (fixed once it has been read), and its\n"
                                   "# context sources (change them any time). Made from config.toml's [context] and "
                                   "[groups].\n"
                                   'policy = "p"\ncontext_sources = ["f"]\n\n[options]\n'
                                   "# this group's overrides of the policy's options\nx = 1\ny = \"z\"\n")
            group_settings.make_group_from(a, b, "a", "b")
            self.assertEqual(open(b + ".toml", encoding="utf-8").read(), text.replace("The group a:", "The group b:"))
            with self.assertRaises(OSError):
                group_settings.make_group_from(os.path.join(tmp, "none"), b, "none", "b")

    def test_the_model_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = ag_home.Home(tmp)
            h.ensure()
            got = h.set_llm("x/y", api_base="http://h", key_env="")
            self.assertEqual(got, {"model": "x/y", "api_base": "http://h"})
            self.assertEqual(h.model(), "x/y")
            with open(h.config_path, "a", encoding="utf-8") as fh:
                fh.write("[context.model.broken\n")
            with self.assertRaisesRegex(ag_home.ConfigError, "Expected"):     # as before: the file read, not TOML
                h.set_llm("z/w")


MINE = '''
from lighthouse.agents.context.interface.policy import Context, Policy
from lighthouse.agents.context.policies.proactive_context_manager.events import EVENT_TYPES


class Everything(Policy):
    """A policy of the user's own, in the home's plugins/."""
    name = "everything"
    event_types = EVENT_TYPES

    def __init__(self, format, options):
        self.format, self.options = format, options

    def read(self, conn, read):
        return Context([], [], None)
'''


class PluginPolicyTest(unittest.TestCase):
    """A policy of the user's own -- a file in the home's plugins/, named in config.toml's catalog and made a new
    group's default -- still loads: a group made of the settings gets it, with its options over the catalog's."""

    def test_a_group_runs_a_policy_of_the_user_s_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "ag")
            h = ag_home.Home(root)
            h.ensure()
            with open(os.path.join(h.plugins, "mine.py"), "w", encoding="utf-8") as fh:
                fh.write(MINE)
            text = open(h.config_path, encoding="utf-8").read().replace(
                'policy = "proactive_context_manager"', 'policy = "mine"', 1)
            with open(h.config_path, "w", encoding="utf-8") as fh:
                fh.write(text + '\n[context.policies.mine]\nfile = "mine.py"\nclass = "Everything"\n'
                                'options = { depth = 2 }\n')
            with paths.at(root):
                manager = h.manager("g")
                self.assertEqual((manager.policy.name, manager.policy.options), ("everything", {"depth": 2}))
                self.assertEqual(h.group("g").policy, "mine")                       # the group's file, made of them
                self.assertEqual(found.group_config("g").context_sources, [])   # [groups]', written: none since step 40


class OneErrorTest(unittest.TestCase):
    """One ConfigError: ag's home's, ag's command's and the runtime's are one class (BadSetting one of it). (Refused is
    not one: the supervisor's, its client's and the log service's are core's and the supervisor's own, which may import
    nothing of the agent layer -- AgentAPI's Refused is the wire's.)"""

    def test_one_class(self):
        from lighthouse.agents import settings
        self.assertIs(ag_home.ConfigError, settings.ConfigError)
        self.assertIs(cli_config.ConfigError, settings.ConfigError)
        self.assertIs(runtime_config.ConfigError, settings.ConfigError)
        self.assertIs(runtime_config.BadSetting, settings.BadSetting)
        self.assertTrue(issubclass(settings.ConfigError, ValueError))

    def test_one_not_written(self):
        """And the log's NotWritten one class: core's writer's and ag's store's are writes.py's (three before)."""
        from lighthouse.agents.context.store import log_writes as ag_log
        from lighthouse.core.log import writer, writes
        self.assertIs(writer.NotWritten, writes.NotWritten)
        self.assertIs(ag_log.NotWritten, writes.NotWritten)


if __name__ == "__main__":
    unittest.main()
