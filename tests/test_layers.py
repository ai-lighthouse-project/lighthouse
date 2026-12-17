"""The layers' import rules (DESIGN.md, "Two layers"; "Step 19b"), checked on every module's imports, at any depth -- an
import inside a function counts as much as one at the top.

    ag, lighthouse           import nothing of the application layer (its Python: the SDK, lighthouse/sdk/ -- lighthouse_app,
                          lighthouse_interface -- the harness, lighthouse/testing/, and application_layer/, the old names'
                          forwarders until 15.13), nor of agent_layer/ (since step 19b only the edit guard's old path:
                          a script, for the agents launched before it)
    the application layer imports of lighthouse only core (lighthouse.core), its libraries of no layer (lighthouse.utils) and
                          AgentAPI -- its contract (lighthouse.agents.protocols), the model's records and errors it
                          carries (lighthouse.agents.model), and the agent service's client side (AGENT_API: its client,
                          where it runs, a process's ties to an agent, the home it keeps to, and in one process its
                          handlers) -- never the agent service behind it nor its parts (`.parts`); and nothing of ag --
                          in every one of its packages (lighthouse_interface, lighthouse_app, the harness, the forwarders:
                          the server and the installer gone since step 15.12a, the rest moved into lighthouse/ in 15.12b),
                          at any depth; nor names the agent layer's own folder of
                          the home, <home>/agent_layer/, nor its database (step 13: its store's)
    model                 lighthouse/agents/model (step 19b): the agent layer's typed records, which every part of it
                          imports, import the standard library alone -- no part of the agent layer, no I/O
    the agent layer's parts  lighthouse/agents/ (step 22.4a, DESIGN.md "Step 22: the agent layer by its parts"):
                          organization, knowledge, execution (execution/: runtime/, harnesses/ and model_calls/, since
                          step 22.5b) and context -- a part imports of the agent layer only model/, protocols/, the
                          settings (settings/, since step 22.5b), the shared modules db.py (agents.db) and log.py (the
                          log's words), and itself, never another part -- knowledge also reading events through the
                          harnesses' classes; protocols/ imports model/ and itself;
                          service/, the agent service, imports every part, and makes and hands them to one another
                          alone, and no module but its process.py sets another module's attribute (no module-level
                          wiring). Every import across them left is named below (PARTS_STILL_IMPORT), with the phase
                          that takes it away; no folder of the list named
    state                 lighthouse/agents/knowledge/state (step 20b): the reducer, its follower and the log's events
                          after a row, alone -- it imports of Lighthouse only the model, the shared db.py and log.py, the
                          utilities and core, and of the rest the standard library
    utils                 lighthouse/utils/ (step 20, its first part): plain libraries of no layer -- a utility imports
                          nothing of Lighthouse but other utilities, and of the rest the standard library and what
                          pyproject.toml declares; any layer, and ag, may import one; the supervisor only
                          lighthouse.utils.terminal and lighthouse.utils.processes, which import the standard library alone;
                          nothing imports a module left at a utility's old place for processes started before it moved
                          (FORWARDERS)
    core                  lighthouse/core (step 18): imports nothing of the layers above it -- the application, ag,
                          lighthouse.agents -- which both reach it the same way; and the supervisor, lighthouse/core/supervisor,
                          run as a script by its path (never imported), imports nothing of Lighthouse but its two
                          standard-library utilities, not even core: lighthouse/core/__init__.py imports nothing
    rpc, services         lighthouse/utils/rpc (step 22.1), the one request protocol: the standard library alone, nothing of
                          Lighthouse but itself; lighthouse/core/services, the declared services, pools and jobs: of Lighthouse
                          only core and the utilities
    the platform          lighthouse/platform/src, in TypeScript (DESIGN.md, "Step 15b", step 5): only connections/ imports
                          Node's network modules (node:net, node:http, node:https, node:http2, node:tls, node:dgram),
                          and nothing imports node:child_process -- a program it runs is a job of the supervisor
                          (connections/services/jobs.ts), an app's backend a process the supervisor starts
    the top level         holds no Python package of Lighthouse's but ag, lighthouse, application_layer, tests and tests/context
                          (ag's), and agent_layer's one script, and Python scripts of apps/ and frontend/ (@lighthouse/ui's
                          drawing scripts, run by hand): what is added goes into one of them (Lighthouse comes
                          with no app: each is a repository of its own)

Each rule has a list of the imports still allowed while the code moves (DESIGN.md, "Plan"). An entry is a known
exception, not a permission: the test fails when a new one appears, and also when a listed one is gone, so the list is
kept to what is still true and only shrinks.
"""

import ast
import os
import unittest
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIRE = "lighthouse.agents.protocols.agent_api"     # AgentAPI's wire types, generated: knowledge, the service map to them

AG = ("lighthouse",)                 # the agent layer, core, the supervisor, the utilities, the command: lighthouse/ but the
#                                   application's folders in it (APPLICATION, which _files walks apart)
#: The application layer's Python, by folder (step 15.12b): the SDK's (lighthouse_interface's and lighthouse_app's), the
#: harness, and the old names' forwarders (application_layer/, until 15.13).
APPLICATION = (os.path.join("lighthouse", "sdk"), os.path.join("lighthouse", "testing"), "application_layer")
#: ... and by module: what importing it imports of the application.
APPLICATION_MODULES = ("application_layer", "lighthouse_app", "lighthouse_interface", "lighthouse.testing")
#: The SDK's packages (lighthouse/sdk/'s folders that hold Python), and the forwarders' (application_layer/'s).
SDK_PACKAGES = {"lighthouse_app", "lighthouse_interface"}
FORWARDING_PACKAGES = {"testing"}
#: `lighthouse`, the one command (lighthouse/cli/): the one code that knows every layer (DESIGN.md, "Steps 16-21", 3.1) --
#: its platform's commands start, stop and restart the platform (platform.py, supervised.py).
COMMAND = os.path.join("lighthouse", "cli")

#: AgentAPI as the application imports it (step 22.5b: lighthouse.agents.api's names until then): the contract and what
#: it carries, and the agent service's client side -- its client (which finds it, starts it, and in one process builds its
#: handlers), where it runs and its stop, what ties a process to an agent, the home it keeps to, its handlers in one
#: process (a test's platform, a host made alone).
AGENT_API = ("lighthouse.agents.protocols", "lighthouse.agents.model", "lighthouse.agents.service.client",
             "lighthouse.agents.service.files", "lighthouse.agents.service.environment", "lighthouse.agents.service.where",
             "lighthouse.agents.service.handlers")


def _agent_api(module):
    return any(module == p or module.startswith(p + ".") for p in AGENT_API)


# Imports still allowed, (the importing file, the package it imports): none since step 19b (the agent layer is
# lighthouse/agents/ whole; ag starts no platform, the apps' pollers reach it through its entry points, `ag.pollers`).
AG_STILL_IMPORTS = set()
# What the application layer still imports of lighthouse's agents besides AgentAPI, (the importing file, the module).
APPLICATION_STILL_IMPORTS = {
    # the test harness builds a test's home with the context code itself (step 21: ag's code is the agent layer's) --
    # its paths, its schema, its home's settings, the context service's ops (in the test's process)
    ("lighthouse/testing/home.py", "lighthouse.agents.context.building"),
    ("lighthouse/testing/home.py", "lighthouse.agents.context.store.paths"),
    ("lighthouse/testing/home.py", "lighthouse.agents.context.store.connection"),
    ("lighthouse/testing/home.py", "lighthouse.agents.context.service"),
}
# What the application layer still imports of ag and lighthouse, (the importing file, the package it imports): the
# test harness alone, which stays so. The server knows harnesses through AgentAPI (`harnesses`, `start` with none named,
# an EDIT hook the agent layer runs as each harness takes one).
APPLICATION_STILL_IMPORTS_AG = {
    # the harness builds a test's home with ag's own code -- its hooks' server, its adaptors, its paths and keys
    ("lighthouse/testing/home.py", "lighthouse"),          # the harnesses' adaptors, the context code
    ("lighthouse/testing/serve.py", "lighthouse"),         # the command's supervised start (lighthouse.cli)
    ("lighthouse/testing/platform.py", "lighthouse"),      # the same, every test platform's (step 15.0)
}
# The modules of the application that open the agent layer's database: none since step 21's home move took the list's
# folders (step 19b, phase 4: folders/kept.py, until then) into the platform's own.
STILL_OPENS: set = set()
# The Python packages at the top level: the application layer, ag (until step 21 moves it), lighthouse (the agent layer,
# core, the supervisor), the tests: Lighthouse's and ag's (tests/context, its CI job of their own); and agent_layer/, which
# holds one script: the edit guard's old path, which agents launched before step 19b run by it.
TOP_LEVEL = {"lighthouse", "application_layer", "tests", "tests/context",   # (application_layer: forwarders, to 15.13)
             "apps",            # the shipped apps: the executor's backend is Python (step 23)
             "frontend",        # @lighthouse/ui's drawing scripts (art/: the avatars, the mark), a developer's, run by hand
             "examples",        # programs the docs point to, run by their readers (step 28: Messenger, a connected app)
             "assets",          # the README's pictures: src/works_with.py draws its "works with" badge, run by hand
             "tools"}           # the rename's scripts (tools/rename/: RENAME.md), run by hand on a checkout
# Folders that hold no Python of the repository's: made by a tool (an install, a build), never committed.
MADE = ("node_modules", "__pycache__", "build", "dist")


def _application(module):
    """Whether `module` is the application layer's (APPLICATION_MODULES)."""
    return any(module == m or module.startswith(m + ".") for m in APPLICATION_MODULES)


def _of_lighthouse(module):
    """Whether `module` is Lighthouse's own: the application's, or lighthouse's."""
    return _application(module) or _top(module) == "lighthouse"


def _files(package):
    """The Python files under `package` (a folder of ROOT), but those of an application folder in it (APPLICATION),
    which is walked as a package of its own."""
    top = os.path.join(ROOT, package)
    for folder, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", "static", "vendor")
                   and os.path.relpath(os.path.join(folder, d), ROOT) not in APPLICATION]
        for name in files:
            if name.endswith(".py"):
                yield os.path.join(folder, name)


def _is_module(dotted):
    path = os.path.join(ROOT, *dotted.split("."))
    return os.path.isfile(path + ".py") or os.path.isfile(os.path.join(path, "__init__.py"))


def _imported(path):
    """The absolute modules `path` imports, anywhere in it: `from application_layer.server import tasks` imports
    application_layer.server.tasks, `from application_layer.installer import finding` application_layer.installer."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                name = f"{node.module}.{alias.name}"
                yield name if _is_module(name) else node.module


def _imported_relative_too(path):
    """`_imported`'s modules, and those its relative imports name, made absolute by where `path` is: `from .processes
    import alive` in lighthouse/agents/context/store/operations.py imports lighthouse.agents.context.store.processes."""
    yield from _imported(path)
    package = os.path.relpath(os.path.dirname(path), ROOT).split(os.sep)
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            base = package[:len(package) - (node.level - 1)]
            head = ".".join(base + ([node.module] if node.module else []))
            for alias in node.names:
                name = f"{head}.{alias.name}"
                yield name if _is_module(name) else head


def _made(name):
    return name.startswith(".") or name in MADE or name.endswith(".egg-info")


def _holds_python(top):
    """Whether the folder `top` holds a Python module, at any depth (but in what a tool made)."""
    for folder, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if not _made(d)]
        if any(name.endswith(".py") for name in files):
            return True
    return False


def _top(module):
    return module.split(".")[0]


def _crossings(packages, forbidden, allowed=lambda module: False, precise=False):
    """{(file, the forbidden package it imports)} for every module of `packages` (`forbidden(module)`: whether it is);
    `precise`: the module it imports."""
    found = set()
    for package in packages:
        for path in _files(package):
            rel = os.path.relpath(path, ROOT)
            for module in _imported(path):
                if forbidden(module) and not allowed(module):
                    found.add((rel, module if precise else _top(module)))
    return found


class LayersTest(unittest.TestCase):
    def assertOnly(self, found, still_allowed):
        new = sorted(found - still_allowed)
        gone = sorted(still_allowed - found)
        self.assertFalse(new, f"imports across the layers: {new}")
        self.assertFalse(gone, f"no longer imported, so take them off the list: {gone}")

    def test_nothing_else_at_the_top_level_is_a_python_package(self):
        found = {name for name in os.listdir(ROOT) if os.path.isdir(os.path.join(ROOT, name)) and not _made(name)
                 and _holds_python(os.path.join(ROOT, name))}
        self.assertEqual(found - TOP_LEVEL, set(), f"Python at the top level besides {sorted(TOP_LEVEL)}: it goes into "
                                                   "one of them")

    def test_lighthouse_imports_nothing_of_the_application_but_its_command(self):
        """lighthouse/ imports nothing of the application (APPLICATION_MODULES) but `lighthouse`, the one command (COMMAND),
        which knows every layer."""
        found = {(f, m) for f, m in _crossings(AG, _application) if not f.startswith(COMMAND + os.sep)}
        self.assertOnly(found, AG_STILL_IMPORTS)

    def test_ag_is_gone(self):
        """Step 21: ag's code is the agent layer's (lighthouse/agents/context/) and the command's (lighthouse/cli/); no ag/,
        no agent_layer/ (the edit guard's old path, for agents from before step 19b: none outlives step 21's restart)."""
        for gone in ("ag", "agent_layer", "ag_tests", "harness_kit"):
            self.assertFalse(os.path.exists(os.path.join(ROOT, gone)), gone)

    def test_the_application_never_opens_the_agent_layer_s_own_folder(self):
        """The agent layer's data is its own (step 13): its folder of Lighthouse's home, <home>/agents/ -- its database,
        its files -- is known to the agent layer's store alone, which the application never imports; and no module of
        the application names it, nor its database, to reach it by a path of its own (its words: a docstring may say
        where it is). STILL_OPENS, the exceptions, is empty since step 21's home move took the list's folders into the
        platform's database."""
        from lighthouse.core import home as own
        found = set()
        for package in APPLICATION:
            for path in _files(package):
                rel = os.path.relpath(path, ROOT)
                if rel in STILL_OPENS:
                    continue
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), path)
                docs = {id(n.body[0].value) for n in ast.walk(tree)
                        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                        and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
                # (its folder's name, "agents", is a word the platform says everywhere: named as a part of a path, it
                # is an argument of os.path.join)
                joined = {id(a) for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                          and n.func.attr == "join" for a in n.args}
                for node in ast.walk(tree):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs and (
                            (node.value == own.AGENT_FOLDER and id(node) in joined) or own.AGENT_DATABASE in node.value
                            or f"/{own.AGENT_FOLDER}/" in node.value):
                        found.add((rel, node.value))
        self.assertEqual(found, set())
        for rel in STILL_OPENS:                          # the exception is still one (else: off the list)
            with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                self.assertIn(f'"{own.AGENT_FOLDER}"', fh.read(), rel)

    def test_the_agent_layer_imports_nothing_of_the_platform_s_folders(self):
        """The list's folders are the platform's (step 19b, phase 4): no part of the agent layer keeps, reads or names a
        module of them -- it is told each coordinator agent's scope."""
        found = {(os.path.relpath(path, ROOT), m) for path in _files(os.path.join("lighthouse", "agents"))
                 for m in _imported(path) if _application(m)}
        self.assertEqual(found, set())
        gone = [n for n in ("folders", "gatherer_folders", "coordinators", "group_admin")
                if os.path.exists(os.path.join(ROOT, "lighthouse", "agents", "organization", n + ".py"))]
        self.assertEqual(gone, [], "the agent layer's folders: the platform's (lighthouse/platform/src/relationships/tree/)")

    def test_the_application_layer_uses_only_agent_api(self):
        """Of lighthouse's agents, the application imports AgentAPI alone (AGENT_API: its contract, lighthouse.agents.protocols
        -- its data and what is generated of it -- the model's records it carries, the agent service's client side)."""
        found = set()
        for package in APPLICATION:
            for path in _files(package):
                for module in _imported(path):
                    if (module == "lighthouse.agents" or module.startswith("lighthouse.agents.")) and not _agent_api(module) \
                            and not module.startswith("lighthouse.agents.execution.harnesses"):     # (the harness: listed below)
                        found.add((os.path.relpath(path, ROOT), module))
        self.assertOnly(found, APPLICATION_STILL_IMPORTS)

    def test_the_application_layer_imports_nothing_of_ag(self):
        """Every package of the application layer, walked to any depth: none imports ag or lighthouse but core (lighthouse.core:
        both layers reach it the same way), the libraries of no layer (lighthouse.utils) and AgentAPI, besides the known
        exceptions above -- nor its own (the harness, lighthouse.testing) and `lighthouse` itself (its __init__: the SDK's
        folder first on sys.path, which the forwarders import). Its packages are found, not assumed, so a package added
        -- or one gone -- is seen."""
        def packages(top):
            top = os.path.join(ROOT, top)
            return {name for name in os.listdir(top) if os.path.isdir(os.path.join(top, name)) and not _made(name)
                    and _holds_python(os.path.join(top, name))}
        self.assertEqual(packages(os.path.join("lighthouse", "sdk")), SDK_PACKAGES)
        self.assertEqual(packages("application_layer"), FORWARDING_PACKAGES)
        def core_or_api(module):
            return any(module == p or module.startswith(p + ".") for p in ("lighthouse.core", "lighthouse.utils")) \
                or _agent_api(module) or _application(module) or module == "lighthouse"
        self.assertOnly(_crossings(APPLICATION, lambda m: _top(m) in AG, allowed=core_or_api),
                        APPLICATION_STILL_IMPORTS_AG)

    def test_the_sdk_imports_nothing_of_lighthouse(self):
        """lighthouse/sdk/ (lighthouse_app, lighthouse_interface): installable alone (its own pyproject.toml), it imports nothing
        of Lighthouse but itself -- the standard library alone (its build, setup.py, setuptools too)."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        found = {(os.path.relpath(path, ROOT), module) for path in _files(os.path.join("lighthouse", "sdk"))
                 for module in _imported(path) if _top(module) not in stdlib | SDK_PACKAGES
                 and not (path.endswith(os.sep + "setup.py") and _top(module) == "setuptools")}
        self.assertEqual(found, set())

    def test_core_imports_nothing_of_the_layers_above(self):
        """lighthouse/core: nothing of the application, ag, nor lighthouse's agents."""
        found = set()
        for path in _files(os.path.join("lighthouse", "core")):
            for module in _imported(path):
                if _application(module) or module == "lighthouse.agents" or module.startswith("lighthouse.agents."):
                    found.add((os.path.relpath(path, ROOT), module))
        self.assertEqual(found, set())

    def test_the_model_imports_nothing_but_the_standard_library(self):
        """lighthouse/agents/model: the records the agent layer's parts pass one another, each part importing them -- so
        they import none of the parts, nor anything but the standard library (and one another)."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        own = "lighthouse.agents.model"
        found = {(os.path.relpath(path, ROOT), module) for path in _files(os.path.join("lighthouse", "agents", "model"))
                 for module in _imported(path)
                 if _top(module) not in stdlib and module != own and not module.startswith(own + ".")}
        self.assertEqual(found, set())

    def test_knowledge_and_the_service_alone_import_the_wire(self):
        """The wire's types (protocols/agent_api.py, generated from AgentAPI's data: DESIGN.md, "Step 20c") are made of the
        domain's, and the domain's of them, by knowledge (its reads answer them) and the agent service (its handlers)
        alone -- the contracts declare and carry them -- so execution, organization, context and the model name none of
        them."""
        allowed = tuple(os.path.join("lighthouse", "agents", p) + os.sep for p in ("knowledge", "service", "protocols"))
        found = {(os.path.relpath(path, ROOT), m) for path in _files(os.path.join("lighthouse", "agents"))
                 if not os.path.relpath(path, ROOT).startswith(allowed)
                 for m in _imported(path) if m == WIRE or m.startswith(WIRE + ".")}
        self.assertEqual(found, set())

    def test_the_supervisor_imports_nothing_of_lighthouse(self):
        """lighthouse/core/supervisor: the standard library alone, and of Lighthouse only its two standard-library utilities
        (lighthouse/utils/terminal, lighthouse/utils/processes: step 20) -- it runs as a script, changing it ends every
        agent. Nothing imports it (it is run by its path: core's client's SUPERVISOR), and core's package file imports
        nothing: so none of core is loaded in it."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        found = {(os.path.relpath(path, ROOT), module) for path in _files(SUPERVISOR)
                 for module in _imported(path) if _top(module) not in stdlib
                 and not any(module == u or module.startswith(u + ".") for u in SUPERVISOR_UTILS)}
        self.assertEqual(found, set())
        dotted = SUPERVISOR.replace(os.sep, ".")
        importers = {os.path.relpath(path, ROOT) for package in AG + APPLICATION + ("tests",)
                     for path in _files(package) for module in _imported_relative_too(path)
                     if module == dotted or module.startswith(dotted + ".")}
        self.assertEqual(importers, set())
        self.assertEqual(set(_imported_relative_too(os.path.join(ROOT, "lighthouse", "core", "__init__.py"))), set())

    def test_the_supervisor_run_as_a_script_loads_nothing_of_core(self):
        """As core's client starts it (`python -I -S <its path>`): of Lighthouse, its utilities' packages alone."""
        import subprocess
        import sys
        script = os.path.join(ROOT, SUPERVISOR, "supervisor.py")
        from lighthouse.core.clients import supervisor as client
        self.assertEqual(os.path.realpath(client.SUPERVISOR), os.path.realpath(script))
        probe = ("import runpy, sys\nsys.argv = ['supervisor.py', '--help']\ntry:\n"
                 f"    runpy.run_path({script!r}, run_name='__main__')\nexcept SystemExit:\n    pass\n"
                 "print(sorted(m for m in sys.modules if m == 'lighthouse' or m.startswith('lighthouse.')))")
        got = subprocess.run([sys.executable, "-I", "-S", "-c", probe], capture_output=True, text=True, timeout=60)
        loaded = eval(got.stdout.strip().splitlines()[-1])
        self.assertTrue(loaded, got.stderr)
        self.assertEqual([m for m in loaded if m not in ("lighthouse", "lighthouse.utils") and not any(
            m == u or m.startswith(u + ".") for u in SUPERVISOR_UTILS)], [])

    def test_the_daemon_is_the_agent_layer_s_and_its_client_agentapi_s(self):
        """The agent service (lighthouse/agents/service/) is agent layer: the application starts it as a process, and
        reaches it through the platform's client (service/client.py: since step 22.4b the service's own, which finds
        it, starts it and, in-process, builds its handlers) and the client side beside it (AGENT_API), which import
        nothing of the application -- nor does anything of the service."""
        for path in _files(os.path.join("lighthouse", "agents", "service")):
            self.assertEqual({m for m in _imported(path) if _application(m)}, set(), path)
        found = {(os.path.relpath(path, ROOT), module) for package in APPLICATION for path in _files(package)
                 for module in _imported(path) if module.startswith("lighthouse.agents.service") and not _agent_api(module)}
        self.assertEqual(found, set())

    def test_the_application_never_reaches_the_agent_side_behind_agent_api(self):
        found = set()
        for package in APPLICATION:
            for path in _files(package):
                rel = os.path.relpath(path, ROOT)
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), path)
                found |= {(rel, module) for module in _imported(path)
                          if module.startswith("lighthouse.agents.service") and not _agent_api(module)
                          or module.startswith("lighthouse.agents.service.handlers.testing")}
                found |= {(rel, node.attr) for node in ast.walk(tree)
                          if isinstance(node, ast.Attribute) and node.attr in ("parts", "_local")}
        self.assertEqual(found, set())


# ---------------------------------------------------------------- the agent layer's parts (step 22.4a)

AGENTS = os.path.join("lighthouse", "agents")
#: What lighthouse/agents/ holds (DESIGN.md, "Step 22: the agent layer by its parts"): the parts -- organization,
#: knowledge, execution (execution/: runtime/, harnesses/, model_calls/), context -- the agent service that holds them
#: (service/), and what they share (model/, protocols/, settings/, db.py, log.py). (AgentAPI's names for the
#: application, api/, went with step 22.5b: it imports the modules themselves, AGENT_API.)
TOP = {"model", "protocols", "settings", "db", "log", "organization", "knowledge", "execution", "context", "service"}
#: The parts, each a package of lighthouse/agents/.
PARTS = {"organization": ("organization",), "knowledge": ("knowledge",), "execution": ("execution",),
         "context": ("context",)}
#: What every part may import of the agent layer besides itself: the model, the contracts, the settings
#: (lighthouse/agents/settings/: config.toml and groups/<g>.toml, read and written), agents.db's opener and the log's words.
SHARED = ("lighthouse.agents.model", "lighthouse.agents.protocols", "lighthouse.agents.settings", "lighthouse.agents.db",
          "lighthouse.agents.log")
#: And knowledge, the harnesses' classes: how each reads its events (its parts), and what each is.
KNOWLEDGE_READS = ("lighthouse.agents.execution.harnesses",)
#: Every import of a part from another left, (the importing file, the module) -- each a known exception, with why it
#: is left (the test fails when one is gone, so the list only shrinks):
PARTS_STILL_IMPORT = {
    # Left after step 22 (22.5b: runtime/ and harnesses/ under execution/, the claims execution's, SessionError the
    # model's), each with why -- what would take it away is a change of behaviour or of a call's shape, not a move:
    #
    # launching and the runtime make what a run needs of the context code in their own process: a launch's contract
    # checked before the harness starts (the policy's event types against the adaptor's) and a new group's settings
    # made (building.py, at the home's paths) -- asked of the context service instead, `lighthouse <harness>` from a shell
    # would need one running before it could start -- and the context sources a new group gets, by name, as the apps'
    # folders declare them (sources/found.py)
    ("lighthouse/agents/execution/harnesses/launching.py", "lighthouse.agents.context.building"),
    ("lighthouse/agents/execution/harnesses/launching.py", "lighthouse.agents.context.store.paths"),
    ("lighthouse/agents/execution/runtime/config.py", "lighthouse.agents.context.sources.found"),
    ("lighthouse/agents/execution/runtime/sessions.py", "lighthouse.agents.context.building"),
    ("lighthouse/agents/execution/runtime/sessions.py", "lighthouse.agents.context.store.paths"),
    # the runtime reads what an agent's records say of its turns (knowledge's agent_records: when a message was typed,
    # a read hung up on, the harness a session ran on) and organization's records of groups (the group an agent's
    # writes run under, the group it launches in, a discarded agent's scope forgotten) in its runners' own calls:
    # handed in instead, through protocols/knowledge.py and organization.py, the registry and every runner would take
    # them -- the runtime's calls' shapes changed, for a later step
    ("lighthouse/agents/execution/runtime/runner.py", "lighthouse.agents.knowledge.agents.agent_records"),
    ("lighthouse/agents/execution/runtime/sessions.py", "lighthouse.agents.knowledge.agents.agent_records"),
    ("lighthouse/agents/execution/runtime/actions.py", "lighthouse.agents.organization.members"),
    ("lighthouse/agents/execution/runtime/agents.py", "lighthouse.agents.organization.kept_scopes"),
    ("lighthouse/agents/execution/runtime/agents.py", "lighthouse.agents.organization.members"),
    ("lighthouse/agents/execution/runtime/launch.py", "lighthouse.agents.organization.members"),
    # History's tasks and the read log, read in knowledge's process by the context side's own SQL (history.py): asked of
    # the context service (`tasks`, `reads`, `read_items`) they were slower, a round trip and megabytes of JSON a read
    # (DESIGN.md, "As built (22.4a)")
    ("lighthouse/agents/knowledge/history/reads.py", "lighthouse.agents.context.history"),
    ("lighthouse/agents/knowledge/history/tasks.py", "lighthouse.agents.context.history"),
    # which groups the home has (their settings, less those merged into another: organization's merged_groups) and each
    # channel's group (organization's `group` records, members.py's reader, kept per file): knowledge's own reader of
    # them would be a second copy of members.py's
    ("lighthouse/agents/knowledge/agents/home.py", "lighthouse.agents.organization.members"),
    ("lighthouse/agents/knowledge/agents/placement.py", "lighthouse.agents.organization.members"),
    ("lighthouse/agents/knowledge/history/files.py", "lighthouse.agents.organization.members"),
    ("lighthouse/agents/knowledge/history/watched.py", "lighthouse.agents.organization.members"),
    ("lighthouse/agents/knowledge/state/tail.py", "lighthouse.agents.organization.members"),
}
#: Where a part is made and handed to another: the service alone (process.py's `build`, `start_watching`, `shutdown`).
#: Each is the class (or function) that makes one of the agent side's parts; made in its own module, a test, or the
#: service only.
PARTS_MADE = {"Sessions", "Coordination", "RingsHub", "Kept", "CallLog", "Follower", "Listener", "Fallback",
              "LogFollower", "Records"}
#: Made elsewhere all the same, and why (an entry the test finds gone fails it, so the list only shrinks).
MADE_ELSEWHERE = {
    # AgentAPI over no platform's parts (handlers' `alone`): its `state` and `changes` read by a follower of its own
    (os.path.join(AGENTS, "service", "handlers", "feeds.py"), "Follower"),
    # the context model's clients' log of their own calls (context/models/calllog.py's CallLog: of the policies' model
    # calls, no part of the agent side -- knowledge's CallLog, a part, is another class of the same name)
    (os.path.join(AGENTS, "context", "models", "cli_client.py"), "CallLog"),
    (os.path.join(AGENTS, "context", "models", "litellm_client.py"), "CallLog"),
}
#: A module of the agent layer that sets another module's attribute: none but the service's process -- the one place
#: the process's switches are flipped -- and these, each said why (the list only shrinks).
SETS_ELSEWHERE = {
    # a library's own switch: LiteLLM's debug lines off, as its client is made (the context model's)
    (os.path.join(AGENTS, "context", "models", "litellm_client.py"), "litellm.suppress_debug_info"),
}
#: State (step 20b): the reducer, its follower and the log's events after a row (knowledge/state/'s step.py, follow.py,
#: tail.py) -- each imports of Lighthouse only the model, the shared db.py and log.py, state itself, an agent's records
#beside : the reducer (knowledge/agents/agent_records.py: the store's until step 22.4a), the utilities (lighthouse.utils)
#and core : (the home's paths and the log's read schema: step 20c's rule), and of the rest the standard library.
STATE = os.path.join(AGENTS, "knowledge", "state")
STATE_MODULES = ("step.py", "follow.py", "tail.py")
STATE_IMPORTS_ONLY = ("lighthouse.agents.model", "lighthouse.agents.db", "lighthouse.agents.log",
                      "lighthouse.agents.knowledge.state", "lighthouse.agents.knowledge.agents.agent_records", "lighthouse.utils",
                      "lighthouse.core")
#: What it imports besides, each said why (the list only shrinks).
STATE_STILL_IMPORTS = {
    # which groups the home has, read of organization's members.py (PARTS_STILL_IMPORT's, with why)
    (os.path.join(STATE, "tail.py"), "lighthouse.agents.organization.members"),
}
#: The list's folders are the platform's (phase 4): the agent layer names none of their tables or records -- but these,
#: each said why (the list only shrinks).
FOLDER_WORDS = {"folder", "folders", "filed", "gatherer_folders", "gatherers_filed", "folders_in_home"}
LIST_WORDS = FOLDER_WORDS - {"folder"}  # a module or function may say "folder": a folder on disk (own.py's, a harness's)
FOLDERS_STILL_NAMED = {
    # the application's records of its list's folders are in the log until step 21's home move: read as no conversation
    # (the agent layer's catalog of event types names them, PLATFORM_RECORDS)
    (os.path.join(AGENTS, "model", "event_types.py"), "folder"),
    (os.path.join(AGENTS, "model", "event_types.py"), "filed"),
    # the field `lighthouse actors list` and `show` give each actor, None here: the platform fills it (folders/actors.py)
    (os.path.join(AGENTS, "service", "listing.py"), "folder"),
    # the application's `place` answer for a subagent (step 26): `lead`, {folder} -- the folder its starter leads now,
    # which the agent layer says back to it in its words (messages.py's `lead`), opaque text
    (os.path.join(AGENTS, "service", "handlers", "actors.py"), "folder"),
    # the executor app's word for a directory (its `stat` and `list` types), which Codex's exec-server translation reads
    (os.path.join(AGENTS, "execution", "harnesses", "codex", "machine.py"), "folder"),
}
#: lighthouse/utils/ (DESIGN.md, "Utilities: `lighthouse/utils/`, the plan"): the plain libraries of no layer. A utility
#: imports nothing of Lighthouse but other utilities, and of the rest the standard library and the packages pyproject.toml
#: declares; core, the agent layer, the platform and ag may import one. The supervisor imports of Lighthouse only these
#: two, which import the standard library alone.
UTILS = os.path.join("lighthouse", "utils")
SUPERVISOR_UTILS = ("lighthouse.utils.terminal", "lighthouse.utils.processes")
#: Where the supervisor is: core's (step 21 moved it from lighthouse/supervisor), run as a script by its path
SUPERVISOR = os.path.join("lighthouse", "core", "supervisor")
#: The one request protocol (step 22.1), and core's declared services, pools and jobs over it
RPC = os.path.join("lighthouse", "utils", "rpc")
SERVICES = os.path.join("lighthouse", "core", "services")
#: The link to another machine (step 23), and the loader a machine is sent first: run there by a Python with nothing else
LINK = os.path.join("lighthouse", "core", "link")
LOADER = os.path.join("lighthouse", "core", "machines", "loader.py")
#: The supervisor's Python client: in the bundle too, for what runs on another machine
CLIENT = os.path.join("lighthouse", "core", "clients", "supervisor.py")
#: A module left at a utility's old place, for the processes started before it moved, which import it lazily (a module
#: path an agent's launch settings name would be one too): the module it forwards to. Nothing in the tree imports one;
#: each is deleted once the live platform has restarted what imports it (the entry's note).
FORWARDERS: dict = {
    # none since step 22.5b's full restart ended every process of before (the relay's old place, step 22.5a's, the last)
}


def _part(module):
    """The part (PARTS' name) or other folder of lighthouse/agents/ `module` is of (the shared modules by their names);
    None for none."""
    p = module.split(".")
    if p[:2] != ["lighthouse", "agents"] or len(p) < 3:
        return None
    return next((name for name, folders in PARTS.items() if p[2] in folders), p[2])


def _part_of_path(rel):
    p = rel.split(os.sep)
    if p[:2] != ["lighthouse", "agents"] or len(p) < 3:
        return None
    return _part(".".join(["lighthouse", "agents", p[2][:-3] if p[2].endswith(".py") else p[2]] +
                          ([p[3]] if len(p) > 3 else [])))


def _agent_files():
    for path in _files(AGENTS):
        yield path, os.path.relpath(path, ROOT)


def _within(module, packages):
    return any(module == p or module.startswith(p + ".") for p in packages)


class AgentPartsTest(unittest.TestCase):
    """The agent layer's parts and how they reach one another (DESIGN.md, "Step 22: the agent layer by its parts": The
    rules), checked on every module's imports at any depth."""

    assertOnly = LayersTest.assertOnly

    def test_a_part_imports_no_other_part(self):
        """A part imports of the agent layer only what is shared (SHARED) and itself -- knowledge also the harnesses'
        classes (KNOWLEDGE_READS) -- never another part, the agent service nor AgentAPI's names: the service is handed
        the parts and reaches each through its interface (protocols/), and what one part needs of another it is
        given."""
        found = set()
        for path, rel in _agent_files():
            src = _part_of_path(rel)
            if src not in PARTS or rel in FORWARDERS:       # (a forwarder runs its new module: nothing imports it)
                continue
            for module in _imported_relative_too(path):
                if _part(module) in (None, src) or _within(module, SHARED) or \
                        (src == "knowledge" and _within(module, KNOWLEDGE_READS)):
                    continue
                found.add((rel, module))
        self.assertOnly(found, PARTS_STILL_IMPORT)

    def test_context_and_execution_import_nothing_of_each_other(self):
        """Context management (lighthouse/agents/context/) decides what a model call sees and names no harness; the model
        calls' path (lighthouse/agents/execution/model_calls/), the harnesses' hooks and adaptors, and pi's and opencode's
        plugins reach it over its interface alone (protocols/context.json, its generated clients) -- no exception
        either way (step 22.5a), but a forwarder at an old place (FORWARDERS)."""
        execution = tuple(f"lighthouse.agents.{f}" for f in PARTS["execution"])
        found = {(rel, m) for path, rel in _agent_files() if _part_of_path(rel) == "context" and rel not in FORWARDERS
                 for m in _imported_relative_too(path) if _within(m, execution)}
        self.assertEqual(found, set())
        model_calls = os.path.join(AGENTS, "execution", "model_calls") + os.sep
        hooks = {os.path.join(AGENTS, "execution", "harnesses", h, f) for h in ("claude", "codex", "agy")
                 for f in ("hook.py", "adaptor.py")}
        found = {(rel, m) for path, rel in _agent_files() if rel.startswith(model_calls) or rel in hooks
                 for m in _imported_relative_too(path) if _within(m, ("lighthouse.agents.context",))}
        self.assertEqual(found, set())
        import re
        context = os.path.join(ROOT, AGENTS, "context") + os.sep
        for folder in (os.path.join(AGENTS, "execution"),):
            for top, _dirs, names in os.walk(os.path.join(ROOT, folder)):
                for name in (n for n in names if n.endswith(".ts")):
                    path = os.path.join(top, name)
                    with open(path, encoding="utf-8") as fh:
                        specs = re.findall(r"""(?:from|import)\s*\(?\s*["'](\.[^"']+)["']""", fh.read())
                    self.assertEqual([x for x in specs if os.path.normpath(os.path.join(top, x)).startswith(context)],
                                     [], os.path.relpath(path, ROOT))

    def test_no_part_imports_the_runtime_s_sessions(self):
        """Neither organization nor knowledge imports the runtime's registry or its sessions module (step 22.4a): what
        they read of the agents started here they are handed (protocols/execution.py's Started), and the facts only
        execution has the agent service puts beside theirs."""
        found = {(rel, m) for path, rel in _agent_files() if _part_of_path(rel) in ("organization", "knowledge")
                 for m in _imported_relative_too(path)
                 if _within(m, ("lighthouse.agents.execution.runtime.sessions", "lighthouse.agents.execution.runtime.registry"))}
        self.assertEqual(found, set())

    def test_the_contracts_import_the_model_alone(self):
        """protocols/ -- every contract between the parts, and nothing that answers one -- imports of the agent layer
        the model and itself (the platform's client, which finds and starts the agent service, is the service's since
        step 22.4b: service/client.py)."""
        found = set()
        for path in _files(os.path.join(AGENTS, "protocols")):
            for module in _imported_relative_too(path):
                if _part(module) in (None, "protocols", "model"):
                    continue
                found.add(module)
        self.assertEqual(found, set())

    def test_every_module_is_of_a_part(self):
        top = os.path.join(ROOT, AGENTS)
        found = {n[:-3] if n.endswith(".py") else n for n in os.listdir(top) if not _made(n)
                 and (n.endswith(".py") or os.path.isdir(os.path.join(top, n)))} - {"__init__"}
        self.assertEqual(found, TOP)
        gone = [n for n in ("store", "state", "view", "coordination", "service.py", "api", "runtime", "harnesses")
                if os.path.exists(os.path.join(top, n))]
        self.assertEqual(gone, [], "step 22's structure: these are gone")

    def test_what_left_the_agent_layer_in_22_4c_stays_out(self):
        """What the agent layer gave up in step 22.4c is read nowhere in it: the kind of work a call does (Chat's
        backend's, frontend/packages/turns/src/work.ts -- no work.py, no part's `doing`), the page's streams (the
        platform's hub, lighthouse/platform/src/overview/hub.ts -- the agent layer's feed watches for none), and which
        group each app instance sits in (the platform's: no module reads the app host's `app_opened` or `app_regrouped`
        records but the catalog that names them)."""
        found = set()
        for path, rel in _agent_files():
            if os.path.basename(rel) == "work.py":
                found.add((rel, "work.py"))
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            feed = rel.endswith((os.path.join("knowledge", "feed.py"), os.path.join("handlers", "rings.py")))
            for n in ast.walk(tree):
                if feed and isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in ("Watch", "watch", "shown"):
                    found.add((rel, n.name))          # (model/watch.py's Watch is another's: `lighthouse actors when`)
                elif isinstance(n, ast.Constant) and n.value in ("doing", "app_opened", "app_regrouped") \
                        and rel != os.path.join(AGENTS, "model", "event_types.py"):
                    found.add((rel, n.value))
                elif isinstance(n, (ast.Name, ast.Attribute)) and (n.id if isinstance(n, ast.Name) else n.attr) in \
                        ("APP_OPENED", "APP_REGROUPED") and rel != os.path.join(AGENTS, "model", "event_types.py"):
                    found.add((rel, n.id if isinstance(n, ast.Name) else n.attr))
        self.assertOnly(found, set())

    def test_only_the_service_makes_the_parts_and_hands_them_on(self):
        """The agent side's parts are made in the agent service alone (and in their own modules), so what one part is
        given of another is the service's to say."""
        found = set()
        service = os.path.join(AGENTS, "service") + os.sep
        for path, rel in _agent_files():
            if rel.startswith(service) and not rel.endswith(("replay.py", "feeds.py")):
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            own = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
            for n in ast.walk(tree):
                if isinstance(n, ast.Call):
                    name = n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id \
                        if isinstance(n.func, ast.Name) else None
                    if name in PARTS_MADE and name not in own:
                        found.add((rel, name))
        self.assertOnly(found, MADE_ELSEWHERE)

    def test_no_module_sets_another_s_attribute_but_the_service(self):
        """No module-level wiring: no part finds another through a module's attribute set from outside it -- the
        process's switches (actions.py's ENABLED, home_index.py's KEEP, launch.py's PLATFORM) are flipped by their own
        modules' calls, and the service's process alone calls them."""
        found = set()
        for path, rel in _agent_files():
            if rel == os.path.join(AGENTS, "service", "process.py"):
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            bound = set()
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    bound |= {a.asname or a.name.split(".")[0] for a in n.names}
                elif isinstance(n, ast.ImportFrom):
                    bound |= {a.asname or a.name for a in n.names}
            for n in ast.walk(tree):
                targets = n.targets if isinstance(n, ast.Assign) else \
                    [n.target] if isinstance(n, (ast.AugAssign, ast.AnnAssign)) else []
                for t in targets:
                    for x in (t.elts if isinstance(t, ast.Tuple) else [t]):
                        if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id in bound:
                            found.add((rel, f"{x.value.id}.{x.attr}"))
        self.assertOnly(found, SETS_ELSEWHERE)

    def test_state_imports_only_the_model_and_the_shared(self):
        """The reducer, its follower and the log's events after a row work out what each agent is doing and nothing
        else (step 20b): what they read of an agent's records is knowledge's, and what tells the platform of a change
        the agent service's."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        found = set()
        for name in STATE_MODULES:
            path = os.path.join(ROOT, STATE, name)
            for module in _imported_relative_too(path):
                if _top(module) in stdlib or _within(module, STATE_IMPORTS_ONLY):
                    continue
                found.add((os.path.relpath(path, ROOT), module))
        self.assertOnly(found, STATE_STILL_IMPORTS)

    def test_the_agent_layer_names_no_folder_of_the_list(self):
        """Neither a module, function or class of it, nor a string naming one of the list's tables or records."""
        found = set()
        for path, rel in _agent_files():
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            for n in ast.walk(tree):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in FOLDER_WORDS:
                    found.add((rel, n.value))
                elif isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name.lower().strip("_") in LIST_WORDS:
                    found.add((rel, n.name))
            name = os.path.basename(rel)[:-3]
            if "folders" in name or name in LIST_WORDS:
                found.add((rel, name))
        self.assertOnly(found, FOLDERS_STILL_NAMED)


#: What the agent layer may know of files (step 20): knowledge reads the apps' records (`file_touched`)
#: and hands them on, a call's files read by the library (readings, who), and a call's words read for its line and
#: the files it says it changes (shell: knowledge's calls.py, call_files.py,
#: codex's code-mode scripts in its facts) -- nothing makes a file record, watches a folder or tells a file's change:
#: apps do. The kind of work a call does is Chat's backend's (step 22.4c).
FILES_READ_BY = {"lighthouse.utils.files.readings": ("lighthouse/agents/knowledge/history/",),
                 "lighthouse.utils.files.who": ("lighthouse/agents/knowledge/history/",),
                 "lighthouse.utils.files.shell": ("lighthouse/agents/knowledge/history/", "lighthouse/agents/execution/harnesses/")}
#: Where the agent layer names the app's records: knowledge (reading them), the log's words (the record types), the
#: catalog, and the hooks' records' list.
FILE_RECORDS_NAMED_IN = ("lighthouse/agents/knowledge/", "lighthouse/agents/log.py", "lighthouse/agents/model/event_types.py",
                         "lighthouse/agents/execution/harnesses/records.py",
                         "lighthouse/agents/service/listing.py")     # (an actor's latest turn's files: `actors show`)
AGENT_LAYER_PACKAGES = (os.path.join("lighthouse", "agents"),)
#: What a shipped app reaches of core, and why: the executor's commands are supervisor processes of its backend's own
#: (DESIGN.md, "Step 23", 4: the capability `processes`), started through the supervisor's client -- standard library
#: alone, as the executor runs on any machine with Python and a supervisor.
SHIPPED_APPS_REACH = {("apps/executor/", "lighthouse.core.clients.supervisor")}


class AgentFilesTest(unittest.TestCase):
    """Nothing about files in the agent layer (step 20): apps record what agents' calls did to files and tell a
    conversation's files' changes; the agent layer reads their records through its view."""

    assertOnly = LayersTest.assertOnly

    def test_the_agent_layer_reads_a_call_s_files_by_the_library_in_its_view_alone(self):
        found = set()
        for package in AGENT_LAYER_PACKAGES:
            for path in _files(package):
                rel = os.path.relpath(path, ROOT)
                for module in _imported(path):
                    if not (module == "lighthouse.utils.files" or module.startswith("lighthouse.utils.files.")):
                        continue
                    places = FILES_READ_BY.get(module)
                    if not (places and any(rel.startswith(p) for p in places)):
                        found.add((rel, module))
        self.assertOnly(found, set())

    def test_no_poller_nor_file_record_is_made_in_the_agent_layer(self):
        found = set()
        for package in AGENT_LAYER_PACKAGES:
            for path in _files(package):
                rel = os.path.relpath(path, ROOT)
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
                tree = ast.parse(text, path)
                for n in ast.walk(tree):
                    if isinstance(n, ast.ClassDef) and (n.name == "Poller" or n.name.endswith("Poller")):
                        found.add((rel, n.name))
                    if isinstance(n, ast.FunctionDef) and n.name in ("add_poller", "set_pollers", "gatherer_pollers",
                                                                     "build_poller"):
                        found.add((rel, n.name))
                if "file_touched" in text and not rel.startswith(FILE_RECORDS_NAMED_IN):
                    found.add((rel, "file_touched"))
        self.assertOnly(found, set())


class UtilsTest(unittest.TestCase):
    """lighthouse/utils/: the plain libraries of no layer (step 20; an empty or absent package passes)."""

    def test_a_utility_imports_nothing_of_lighthouse_but_other_utilities(self):
        found = set()
        for path in _files(UTILS) if os.path.isdir(os.path.join(ROOT, UTILS)) else []:
            for module in _imported(path):
                if _of_lighthouse(module) and not (module == "lighthouse.utils" or module.startswith("lighthouse.utils.")):
                    found.add((os.path.relpath(path, ROOT), module))
        self.assertEqual(found, set())

    def test_the_request_protocol_imports_the_standard_library_alone(self):
        """lighthouse/utils/rpc (step 22.1): every service of every layer speaks it, and a plugin's process may load it
        -- nothing of Lighthouse but itself, of the rest the standard library."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        own = "lighthouse.utils.rpc"
        found = {(os.path.relpath(path, ROOT), module) for path in _files(RPC) for module in _imported_relative_too(path)
                 if _top(module) not in stdlib and module != own and not module.startswith(own + ".")}
        self.assertEqual(found, set())
        self.assertTrue(os.path.isfile(os.path.join(ROOT, RPC, "__init__.py")))

    def test_the_link_imports_the_standard_library_alone(self):
        """lighthouse/core/link and the machines' loader (step 23): sent to another machine as they are (core/machines'
        bundle) and run there by a Python with nothing else -- of Lighthouse, only the link itself; and the bundle holds
        every file of the link its far end imports."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        own = "lighthouse.core.link"
        paths = list(_files(LINK)) + [os.path.join(ROOT, LOADER)]
        found = {(os.path.relpath(path, ROOT), module) for path in paths for module in _imported_relative_too(path)
                 if _top(module) not in stdlib and module != own and not module.startswith(own + ".")}
        self.assertEqual(found, set())
        from lighthouse.core.machines import bundle
        far = {f"lighthouse/core/link/{m.rsplit('.', 1)[1]}.py"
               for m in _imported(os.path.join(ROOT, LINK, "attach.py")) if m.startswith(own + ".")}
        self.assertLessEqual(far | {"lighthouse/core/link/attach.py"}, set(bundle.FILES))

    def test_the_supervisor_s_client_imports_the_standard_library_alone(self):
        """lighthouse/core/clients/supervisor.py (step 23): carried in a machine's bundle beside the supervisor, for what
        runs there -- nothing of Lighthouse, the home's paths it needs its own (the supervisor's rule)."""
        import sys
        stdlib = set(sys.stdlib_module_names)
        found = {m for m in _imported_relative_too(os.path.join(ROOT, CLIENT)) if _top(m) not in stdlib}
        self.assertEqual(found, set())
        from lighthouse.core.machines import bundle
        self.assertIn(CLIENT.replace(os.sep, "/"), bundle.FILES)

    def test_core_s_services_import_of_lighthouse_only_core_and_the_utilities(self):
        """lighthouse/core/services (step 22.1): what runs every layer's processes knows none of them."""
        found = {(os.path.relpath(path, ROOT), module) for path in _files(SERVICES) for module in _imported(path)
                 if _of_lighthouse(module) and not any(module == p or module.startswith(p + ".")
                                                            for p in ("lighthouse.core", "lighthouse.utils"))}
        self.assertEqual(found, set())
        self.assertTrue(os.path.isfile(os.path.join(ROOT, SERVICES, "__init__.py")))

    def test_the_supervisor_s_utilities_are_the_standard_library_s_alone(self):
        import sys
        stdlib = set(sys.stdlib_module_names)
        found = set()
        for dotted in SUPERVISOR_UTILS:
            folder = os.path.join(ROOT, *dotted.split("."))
            paths = list(_files(os.path.join(*dotted.split(".")))) if os.path.isdir(folder) else \
                [folder + ".py"] if os.path.isfile(folder + ".py") else []
            for path in paths:
                for module in _imported(path):
                    if _top(module) not in stdlib and not module.startswith(dotted):
                        found.add((os.path.relpath(path, ROOT), module))
        self.assertEqual(found, set())

    def test_a_utility_imports_of_the_rest_the_standard_library_and_what_lighthouse_declares(self):
        """Besides other utilities: the standard library, and the third-party packages pyproject.toml's dependencies
        name -- what a utility needs is installed with Lighthouse."""
        import re
        import sys
        import tomllib
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
            declared = {re.split(r"[<>=!~;\[ ]", d, maxsplit=1)[0].lower().replace("-", "_")
                        for d in tomllib.load(fh)["project"]["dependencies"]}
        stdlib = set(sys.stdlib_module_names)
        found = set()
        for path in _files(UTILS) if os.path.isdir(os.path.join(ROOT, UTILS)) else []:
            for module in _imported(path):
                if _top(module) not in stdlib and _top(module) != "lighthouse" and _top(module).lower() not in declared:
                    found.add((os.path.relpath(path, ROOT), module))
        self.assertEqual(found, set())

    def test_a_shipped_app_reaches_lighthouse_only_through_its_sdk_and_the_utilities(self):
        """apps/ (a first party app's Python: the executor's backend, step 23): of Lighthouse only the app SDK
        (lighthouse_app, lighthouse_interface) and the libraries of no layer (lighthouse.utils) -- never core, the agent layer,
        the platform or ag ("Apps and context_sources never reach core or the agent layer directly") -- but where
        SHIPPED_APPS_REACH says."""
        found = set()
        for path in _files("apps"):
            rel = os.path.relpath(path, ROOT)
            for module in _imported(path):
                top = _top(module)
                if (_of_lighthouse(module) and not (module == "lighthouse.utils" or module.startswith("lighthouse.utils.")
                                                 or top in SDK_PACKAGES)
                        and not any(rel.startswith(where) and module == m for where, m in SHIPPED_APPS_REACH)):
                    found.add((rel, module))
        self.assertEqual(found, set())

    def test_nothing_imports_a_forwarder(self):
        """A module left at a utility's old place (FORWARDERS) is for the processes started before the move alone:
        nothing in the tree imports it, and it forwards to its utility."""
        forwarders = {old[:-3].replace(os.sep, ".") for old in FORWARDERS}
        found = set()
        for package in AG + APPLICATION + ("tests", "tests/context"):
            for path in _files(package):
                rel = os.path.relpath(path, ROOT)
                found |= {(rel, m) for m in _imported_relative_too(path) if m in forwarders}
        self.assertEqual(found, set())
        for old, new in FORWARDERS.items():
            self.assertTrue(os.path.isfile(os.path.join(ROOT, old)), f"{old}: gone, so off the list")
            self.assertIn(new, set(_imported(os.path.join(ROOT, old))), old)


#: The platform in TypeScript (DESIGN.md, "Step 15b", step 5: the platform and the outside world): its sources, the
#: folder of them that alone reaches the network, Node's modules that do, and those that start a process -- which none
#: imports: a program the platform runs is a job of its supervisor (connections/services/jobs.ts), and an app's
#: backend a process the supervisor starts (its `start`).
PLATFORM_SRC = os.path.join("lighthouse", "platform", "src")
PLATFORM_CONNECTIONS = "connections"
NETWORK_MODULES = {"net", "http", "https", "http2", "tls", "dgram"}
PROCESS_MODULES = {"child_process", "cluster"}
OUTSIDE_RULES = ("DESIGN.md, \"Step 15b\", step 5: only lighthouse/platform/src/connections/ imports node:net, node:http, "
                 "node:https, node:http2, node:tls or node:dgram, and nothing there imports node:child_process -- run a "
                 "program as a job of the supervisor (connections/services/jobs.ts, handed to a part as "
                 "interfaces/services.ts's Jobs), or start a process with the supervisor's `start`")


def _ts_imports(text):
    """The specifiers a TypeScript or JavaScript module imports: `import ... from "x"`, `export ... from "x"`,
    `import "x"`, `import("x")`, `require("x")`."""
    import re
    static = re.findall(r"""(?:^|[\s;])(?:import|export)\s+(?:type\s+)?(?:[^"';]*?\sfrom\s+)?["']([^"']+)["']""", text,
                        re.M)
    return static + re.findall(r"""\b(?:import|require)\(\s*["']([^"']+)["']\s*\)""", text)


class PlatformOutsideTest(unittest.TestCase):
    """How the platform reaches the outside world (OUTSIDE_RULES): the network through connections/ alone, a process
    through the supervisor alone."""

    def test_only_connections_reach_the_network_and_nothing_starts_a_process(self):
        top = os.path.join(ROOT, PLATFORM_SRC)
        found = set()
        for folder, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if not _made(d)]
            for name in names:
                if not name.endswith((".ts", ".mts", ".js", ".mjs")):
                    continue
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, top)
                with open(path, encoding="utf-8") as fh:
                    specs = _ts_imports(fh.read())
                for spec in specs:
                    module = spec[len("node:"):] if spec.startswith("node:") else spec
                    if module in PROCESS_MODULES or (module in NETWORK_MODULES and
                                                     rel.split(os.sep)[0] != PLATFORM_CONNECTIONS):
                        found.add((rel, spec))
        self.assertEqual(sorted(found), [], OUTSIDE_RULES)

    def test_the_rule_reads_every_way_a_module_imports(self):
        self.assertEqual(sorted(_ts_imports('import net from "node:net";\nimport type { X } from "node:http";\n'
                                            'export { y } from "./y.ts";\nconst c = await import("child_process");\n'
                                            'const d = require("node:dgram");\nimport "node:tls";\n')),
                         sorted(["node:net", "node:http", "./y.ts", "child_process", "node:dgram", "node:tls"]))


if __name__ == "__main__":
    unittest.main()
