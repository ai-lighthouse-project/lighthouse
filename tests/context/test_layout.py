"""The parts stay apart.

  * The harness side -- each harness's folder, `lighthouse/agents/execution/harnesses/<folder>/`, and what every harness uses, the
    model calls' path (lighthouse/agents/execution/model_calls/, step 22.5a: ag's `integrations/tools/` once) -- reaches
    the context manager only through its service (lighthouse/agents/protocols/context.json's generated clients), and the
    context manager (`ag_harness/`) knows nothing of any harness but what the harnesses' classes say of themselves.
  * `lighthouse/agents/execution/harnesses/` holds one folder per harness, the stub's, and what they share; each harness's folder
    its class (__init__.py), its plugin's parts (info.py, files.py, launcher.py, calls.py, and for one whose rules
    are here transcript.py, record.py, terminal.py: step 20c), its mark, and the
    context manager's two halves of it: for a Python harness adaptor.py (the POLICY-SPECIFIC half: to_events and
    to_messages) and hook.py (the context manager as its hook); for a TypeScript one its plugin's files (adaptor.ts,
    to_events.ts, to_messages.ts, context_manager.ts, setup.ts). `ag/integrations/tools/` holds ag_connection/ (the ag
    server's client, the protocol), ag_orchestrator/ (call_ag, on ag_connection) and hook_server/ (on neither), and
    reaches into no harness's folder but its rules.
  * ROUTING (every ag_orchestrator -- the tools' and each harness's hook -- and each plugin's setup) orchestrates and
    never looks inside a message: that is the adaptor's, which only its hook reaches, and only through its two
    functions. A harness's hook builds on the tools' ag_orchestrator and ag_connection, its adaptor on the protocol
    alone; the hook server runs it, named by its class.
  * The hook server is generic: it names nothing of any harness, and codex's context manager does not know it is
    what calls it.
  * LAUNCHING: each harness's launch (`<folder>/launcher.py`) is its class's, and its class names its adaptor and
    hook; the one launch path (`launching.py`) names no harness. `ag`'s code names no harness: it finds a harness's
    class by its name, and its settings in config.toml (written from the classes' defaults)."""

import ast
import io
import os
import re
import tokenize
import unittest
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AG_SIDE = ("ag_harness", "ag_interface", "ag_tools", "ag_policies")   # the context manager's packages (its pollers
#                                                                         gone at step 20: context sources, apps')
HARNESS_SIDE = ("integrations",)                     # its package, and its folder
H_DIR = os.path.join("lighthouse", "agents", "execution", "harnesses")
T_DIR = os.path.join("lighthouse", "agents", "context")
M_DIR = os.path.join("lighthouse", "agents", "execution", "model_calls")   # the model calls' path (step 22.5a)
HARNESSES = ("codex", "pi", "opencode", "claude", "antigravity")
FOLDER = {"codex": "codex", "pi": "pi", "opencode": "opencode", "claude": "claude", "antigravity": "agy"}
#: Each harness's folder: what every one has -- its plugin's parts, a module each (DESIGN.md, "Step 20c"), and its
#: mark (the launch modules kept as they were for an agent service of before step 20c: gone with step 21's restart)
#: -- what one whose rules are here has besides (its terminal, transcript and record, and its recordings, tests/), and the context manager's halves of
#: it, by its language.
PARTS = ("__init__.py", "info.py", "files.py", "launcher.py", "calls.py", "mark.svg")
RULES = ("terminal.py", "transcript.py", "record.py", "tests")
HAS_RULES = ("codex", "claude", "antigravity")
#: A harness whose machine tools can go to an executor (step 23.3): its machine part, and Claude Code's stand-ins' data.
MACHINE = {"claude": ("machine.py", "machine_tools.json", "bang.py", "bang_prefix.sh"), "codex": ("machine.py",)}
#: A harness driven headless through its own protocol (DESIGN.md, "Headless drivers"): its driver.
DRIVER = {"claude": ("driver.py",), "codex": ("driver.py",)}
HALVES = {".py": ("adaptor.py", "hook.py"),
          ".ts": ("adaptor.ts", "to_events.ts", "to_messages.ts", "context_manager.ts", "setup.ts")}
#: What the harnesses share, beside their folders.
SHARED = ("__init__.py", "base.py", "launching.py", "contract.py", "registry.py", "records.py",
          "session_files.py", "executor.py", "driver.py",
          "DESIGN.md", "stub", "event_types.gen.ts")   # (the agent layer's event types, pi's and opencode's copy)
PLATFORM_COMMANDS = ("platform.py", "supervised.py", "attach.py", "restart.py")   # restart.py: the platform's restart worker (step 15.1)
TS_IMPORT = re.compile(r"""(?:^|\n)\s*import\s([^;]*?)\sfrom\s+["']([^"']+)["']""")
# The event types the policies expect: named in a harness's adaptor, never in its routing. ("context" is
# left out: it is also pi's event's name.)
TYPE_NAMES = ("user_message", "agent_message", "tool_call", "tool_output")
EXT = {"codex": ".py", "pi": ".ts", "opencode": ".ts", "claude": ".py", "antigravity": ".py"}
TOOLS = os.path.join(REPO, M_DIR) + os.sep                       # (the protocol's shapes, the adaptor contract, call_ag)
CATALOG_COPY = os.path.join(REPO, H_DIR, "event_types.gen.ts")    # the agent layer's event types, generated
#: The context service's interface and its generated clients (step 22.2), and the request protocol's TypeScript client
#: they are over: what the harness side's TypeScript may import beside its own.
CONTRACT = os.path.join(REPO, "lighthouse", "agents", "protocols") + os.sep
RPC = os.path.join(REPO, "lighthouse", "utils", "rpc") + os.sep


#: ag's packages, by the names these rules have for them, and where each is since step 21: the context side's parts
#: (lighthouse/agents/context/) and the command (lighthouse/cli/). A name is a part of the layout the rules speak of.
CTX = os.path.join("lighthouse", "agents", "context")
AG_PACKAGES = {
    "ag_interface": (os.path.join(CTX, "interface"),),
    "ag_policies": (os.path.join(CTX, "policies"),),
    "ag_tools": (os.path.join(CTX, "models"), os.path.join(CTX, "jobs.py"), os.path.join(CTX, "diagnostics.py"),
                 os.path.join(CTX, "feed.py")),
    "ag_harness": (os.path.join(CTX, "manager.py"), os.path.join(CTX, "response.py"),
                   os.path.join(CTX, "store"), os.path.join(CTX, "home"),
                   os.path.join(CTX, "ops.py")),
    # (service.py, the context service's declaration, history.py, its read log read back by agent, and building.py, a
    # group's manager made from the home's settings -- what `lighthouse config` shows, in its own process -- are of none of
    # these; the relay's old place, hook_server/, a forwarder until step 22.5b's full restart, is gone)
    "integrations": (M_DIR,),
    "cli": (os.path.join("lighthouse", "cli"),),
}
#: Modules, by the same names (longest first).
MODULES = sorted(((p[:-3] if p.endswith(".py") else p).replace(os.sep, "."), name)
                 for name, places in AG_PACKAGES.items() for p in places)
MODULES.sort(key=lambda x: len(x[0]), reverse=True)


def folders(top: str):
    """A package's folders and files: ag's by its name (AG_PACKAGES), else the path itself."""
    first, _, rest = top.partition(os.sep)
    if first in AG_PACKAGES:
        return [os.path.join(p, rest) if rest else p for p in AG_PACKAGES[first]]
    return [top]


def name_of(module: str) -> str:
    """A module, named the way the rules name packages: `lighthouse.agents.context.manager` is `ag_harness...`,
    `lighthouse.agents.execution.model_calls.x` is `integrations...`."""
    for prefix, name in MODULES:
        if module == prefix or module.startswith(prefix + "."):
            return name + module[len(prefix):]
    return module


def files(top: str, ext: str):
    for place in folders(top):
        path = os.path.join(REPO, place)
        if os.path.isfile(path):
            if path.endswith(ext):
                yield path
            continue
        for root, dirs, names in os.walk(path):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in names:
                if name.endswith(ext) and not (top.split(os.sep)[0] == "ag_harness" and
                                               os.path.join(root, name).endswith(os.path.join("worker", "jobs.py"))):
                    yield os.path.join(root, name)


def python_imports(path: str):
    """The top-level package of each absolute import in a Python file."""
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (name_of(alias.name).split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield name_of(node.module).split(".")[0]


def part(harness: str, name: str) -> str:
    return os.path.join(REPO, H_DIR, FOLDER[harness], name)


def routing_files():
    """Every file of the harness side's routing: the tools, and each harness's hook (a TypeScript one's
    context_manager.ts and setup.ts)."""
    yield from files("integrations", ".ts")
    yield from files("integrations", ".py")
    for harness in HARNESSES:
        if EXT[harness] == ".py":
            yield part(harness, "hook.py")
        else:
            yield part(harness, "context_manager.ts")
            yield part(harness, "setup.ts")


def ts_relative(path: str):
    """(names, the file it resolves to) for each relative import of a TypeScript file."""
    for names, spec in TS_IMPORT.findall(open(path, encoding="utf-8").read()):
        if spec.startswith("."):
            yield names.strip(), os.path.normpath(os.path.join(os.path.dirname(path), spec))


def rel(path):
    return os.path.relpath(path, REPO)


# The generic context runner treats properties as opaque. These operations work with a specific schema:
# harness-handoff formatting for the requester, and the copied database's scope and replication metadata.
RESPONSE_AND_COPY_OPERATIONS = {
    f"{CTX}/ops.py": {"Ops.expected"},
    f"{CTX}/response.py": {"as_events"},
    f"{CTX}/store/owner.py": {"_seed_pair", "Connection.enqueue_read", "expect", "discard_barrier", "seal_discard",
                             "clear_discard"},
    f"{CTX}/store/owner_incoming.py": {"policy"},
    f"{CTX}/store/owner_policy.py": {"KEYS"},
    f"{CTX}/store/owner_reads.py": {"receive"},
    f"{CTX}/store/owner_scope.py": {"check", "check_import", "_restrict"},
}


def policy_property_uses(path, source):
    allowed = RESPONSE_AND_COPY_OPERATIONS.get(path, set())
    spans = []
    if allowed:
        for node in ast.parse(source).body:
            if isinstance(node, ast.FunctionDef) and node.name in allowed:
                spans.append(node)
            elif isinstance(node, ast.ClassDef):
                spans.extend(method for method in node.body if isinstance(method, ast.FunctionDef)
                             and f"{node.name}.{method.name}" in allowed)
            elif isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in allowed
                                                      for target in node.targets):
                spans.append(node.value)
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        docs = tok.type == tokenize.STRING and tok.string.lstrip("rbfu").startswith(('"' * 3, "'" * 3))
        is_code = tok.type == tokenize.NAME or (tok.type == tokenize.STRING and not docs)
        if is_code and "channel" in tok.string.lower():
            if not any(span.lineno <= tok.start[0] <= span.end_lineno for span in spans):
                yield tok.start[0]


class ContextManagerTest(unittest.TestCase):
    """The context manager's own packages: ag_interface the contract, ag_harness what runs it, ag_policies what
    plugs into it (ag_pollers, until step 20: context sources took their place)."""

    def imports(self, top):
        for path in files(top, ".py"):
            yield path, set(python_imports(path))

    def test_the_interface_imports_none_of_the_others(self):
        for path, imported in self.imports("ag_interface"):
            self.assertEqual(imported & {"ag_harness", "ag_tools", "ag_policies"}, set(), rel(path))

    def test_the_tools_import_the_interface_and_themselves_alone(self):
        for path, imported in self.imports("ag_tools"):
            self.assertLessEqual(imported & set(AG_SIDE + HARNESS_SIDE), {"ag_interface", "ag_tools"}, rel(path))

    def test_policies_import_the_interface_and_themselves_alone(self):
        for top in ("ag_policies",):
            for path, imported in self.imports(top):
                ours = imported & set(AG_SIDE + HARNESS_SIDE)
                self.assertLessEqual(ours, {"ag_interface", top}, rel(path))
                tree = ast.parse(open(path, encoding="utf-8").read())
                deep = [n.level for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level]
                self.assertLessEqual(max(deep, default=0), 2 if top == "ag_policies" else 1, rel(path))  # stays inside

    def test_the_interface_defines_no_event_type(self):
        for path in files("ag_interface", ".py"):
            tree = ast.parse(open(path, encoding="utf-8").read())
            made = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "EventType"]
            self.assertEqual(made, [], f"{rel(path)} defines an event type")
            for node in tree.body:
                if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Constant, ast.Tuple)):
                    names = [t.id for t in node.targets if isinstance(t, ast.Name)]
                    self.assertFalse(set(names) & {"TYPES", "USER_MESSAGE", "ENVIRONMENT_UPDATE", "CONTEXT_STREAM"},
                                     f"{rel(path)} defines {names}")

    def test_the_harness_imports_no_policy(self):
        for path, imported in self.imports("ag_harness"):
            self.assertEqual(imported & {"ag_policies"}, set(), rel(path))

    def test_the_harness_names_no_property(self):
        """Generic context selection and storage leave event properties to the policies."""
        found = []
        for path in files("ag_harness", ".py"):
            with open(path, encoding="utf-8") as fh:
                found.extend(f"{rel(path)}:{line}" for line in policy_property_uses(rel(path), fh.read()))
        self.assertEqual(sorted(set(found)), [])

    def test_the_property_rule_still_checks_generic_context_code(self):
        use = 'def as_events(properties):\n    return properties.get("channel")\n'
        self.assertEqual(list(policy_property_uses(f"{CTX}/manager.py", use)), [2])
        self.assertEqual(list(policy_property_uses(f"{CTX}/store/reads.py", use)), [2])
        self.assertEqual(list(policy_property_uses(f"{CTX}/response.py", use)), [])

    def test_the_settings_name_the_built_in_policy_and_the_context_sources_by_name_alone(self):
        """Step 21 (3.11): a built-in policy is named, never a class path -- the catalog ([context.policies]) is the
        user's own policies' -- and a new group's context sources are names; no pollers."""
        import tomllib
        from lighthouse.agents.context.building import TEMPLATE
        from lighthouse.agents.settings.context import BUILT_IN
        cfg = tomllib.loads(TEMPLATE)
        self.assertEqual(set(cfg) & {"policies", "pollers", "cli", "platform"}, set())
        self.assertIn(cfg["context"]["policy"], BUILT_IN)
        for name, entry in (cfg["context"].get("policies") or {}).items():
            self.assertTrue(entry["class"].startswith("lighthouse.agents.context.policies."), f"policies.{name}: {entry['class']}")
        self.assertTrue(all(isinstance(n, str) for n in cfg["groups"]["context_sources"]))


class SidesTest(unittest.TestCase):
    def harness_side(self, ext):
        yield from files("integrations", ext)
        for harness in HARNESSES:
            yield from files(os.path.join(H_DIR, FOLDER[harness]), ext)

    def test_the_harness_side_imports_nothing_of_the_context_manager(self):
        for path in self.harness_side(".py"):
            self.assertEqual(set(python_imports(path)) & set(AG_SIDE), set(), rel(path))

    def test_the_harness_side_s_typescript_stays_on_the_harness_side(self):
        inside = (TOOLS, os.path.join(REPO, H_DIR) + os.sep, CONTRACT, RPC)     # (never context's: step 22.5a)
        for path in self.harness_side(".ts"):
            for _names, target in ts_relative(path):
                self.assertTrue(target.startswith(inside), f"{rel(path)} imports {target}")

    def test_the_context_manager_side_imports_no_harness(self):
        """What it may know of harnesses is what their classes say of themselves (their facts, lighthouse/agents/
        harnesses' registry: a policy reads a call's tools by its harness's rules) -- never a harness's hook,
        adaptor or launch, nor the tools."""
        for top in AG_SIDE:
            for path in files(top, ".py"):
                imported = set(python_imports(path))
                self.assertEqual(imported & set(HARNESS_SIDE), set(), rel(path))
                for _level, module in imports_of(path):
                    if module.startswith("lighthouse.agents.execution.harnesses."):
                        leaf = module.split(".")[-1]
                        self.assertNotIn(leaf, ("adaptor", "hook", "launch", "launching"), f"{rel(path)} imports {module}")

    def test_there_is_no_adapter_layer_between_them(self):
        self.assertFalse(os.path.exists(os.path.join(REPO, "adapters")))

    def test_the_context_manager_names_no_harness(self):
        for path in (p for top in AG_SIDE for p in files(top, ".py")):
            source = open(path, encoding="utf-8").read()
            for harness in ("codex", "opencode"):
                # openai_codex is OpenAI's SDK, an LLM backend (lighthouse/agents/context/models/cli_client.py), not the harness side
                self.assertNotRegex(source, rf"\bimport\s+{harness}\b|from\s+(?!openai_codex\b)\S*{harness}\S*\s+import",
                                    rel(path))

    def test_every_harness_speaks_to_the_same_service(self):
        """The home's context service (step 22.2), through the generated clients of its interface
        (lighthouse/agents/protocols/context.json): the hooks' model_calls/reach.py, the plugins' model_calls/reach.ts."""
        for reach, generated in (("reach.py", "from lighthouse.agents.protocols import context_client"),
                                 ("reach.ts", '"../../protocols/context_client.ts"')):
            self.assertIn(generated, open(os.path.join(REPO, M_DIR, reach), encoding="utf-8").read())
        for harness in HARNESSES:
            if EXT[harness] == ".py":
                self.assertIn("Context()", open(part(harness, "hook.py"), encoding="utf-8").read(), harness)
            else:
                self.assertIn("new Context(", open(part(harness, "context_manager.ts"), encoding="utf-8").read(),
                              harness)


class FoldersTest(unittest.TestCase):
    def test_execution_holds_what_the_harnesses_share(self):
        """The harness side's tools (ag's integrations/tools/ until step 21, the context side's calls/, client/ and
        hook_server/ until step 22.5a): a model call's path, execution's -- the relay and what starts it, the hook base,
        a turn, a call, the adaptor contract, counting -- and none of them left in context/ (the relay's forwarder, the
        last, gone with step 22.5b's full restart)."""
        for name in ("relay.py", "relays.py", "trace.py", "hook.py", "turn.py", "call.py", "call.ts", "recording.ts",
                     "adaptor.py", "adaptor.ts", "counting.py", "measured.ts", "reach.py", "reach.ts", "protocol.ts"):
            self.assertTrue(os.path.isfile(os.path.join(REPO, M_DIR, name)), name)
        for gone in ("calls", "client", "hook_server"):
            self.assertFalse(os.path.exists(os.path.join(REPO, T_DIR, gone)), gone)

    def test_harnesses_holds_a_folder_per_harness_and_what_they_share(self):
        found = {n for n in os.listdir(os.path.join(REPO, H_DIR)) if n != "__pycache__"}
        self.assertEqual(found, set(FOLDER.values()) | set(SHARED))

    def test_each_harness_is_its_class_facts_launch_and_halves(self):
        for harness in HARNESSES:
            found = {n for n in os.listdir(os.path.join(REPO, H_DIR, FOLDER[harness])) if n != "__pycache__"}
            self.assertEqual(found, set(PARTS) | set(HALVES[EXT[harness]]) | (set(RULES) if harness in HAS_RULES else set())
                             | set(MACHINE.get(harness, ())) | set(DRIVER.get(harness, ())), harness)

    def test_the_tools_reach_into_no_harness(self):
        """Of a harness's folder, the tools may read its rules alone (what a harness is: its parts' modules)."""
        for path in files("integrations", ".py"):
            for _level, module in imports_of(path):
                if module.startswith("lighthouse.agents.execution.harnesses."):
                    rest = module[len("lighthouse.agents.execution.harnesses."):].split(".")
                    if rest[0] in FOLDER.values():
                        self.assertIn(rest[1:], [["transcript"], ["record"], ["terminal"], ["info"], ["files"]],
                                      f"{rel(path)} imports {module}")
            tree = ast.parse(open(path, encoding="utf-8").read())
            self.assertFalse([n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level > 1], rel(path))
        for path in files("integrations", ".ts"):
            for _names, target in ts_relative(path):
                self.assertTrue(target.startswith((TOOLS, CONTRACT, RPC, os.path.join(REPO, H_DIR, "event_types.gen.ts"))),
                                f"{rel(path)} imports {target}")


class RoutingTest(unittest.TestCase):
    def test_every_harness_has_its_two_policy_specific_halves(self):
        for harness in HARNESSES:
            if EXT[harness] == ".py":
                source = open(part(harness, "adaptor.py"), encoding="utf-8").read()
                for name in ("to_events", "to_messages"):
                    self.assertRegex(source, rf"def {name}\(", harness)
            else:
                for module, name in (("to_events", "toEvents"), ("to_messages", "toMessages")):
                    path = part(harness, module + ".ts")
                    self.assertRegex(open(path, encoding="utf-8").read(), rf"function {name}\(", rel(path))

    def test_routing_names_no_event_type(self):
        for path in routing_files():
            source = open(path, encoding="utf-8").read()
            for name in TYPE_NAMES:
                self.assertNotIn(f'"{name}"', source, f"{rel(path)} names {name}")

    def test_the_relay_builds_on_no_other_tool(self):
        """The relay and its stream helpers may only use these relative imports within the model-call tools."""
        relative_imports = {
            "relay.py": {"live_text", "message_markers", "trace"},
            "live_text.py": {"message_markers"},
            "message_markers.py": set(),
            "trace.py": set(),
        }
        for name, allowed in relative_imports.items():
            path = os.path.join(REPO, M_DIR, name)
            for level, module in imports_of(path):
                self.assertFalse(level == 0 and module.startswith("integrations"), f"{rel(path)} imports {module}")
                if level:
                    self.assertEqual(level, 1, f"{rel(path)} imports {'.' * level}{module}")
                    self.assertIn(module, allowed, f"{rel(path)} imports .{module}")

    def test_an_orchestrator_reaches_its_adaptor_only_through_its_adaptor_class(self):
        for harness in ("pi", "opencode"):
            path = part(harness, "context_manager.ts")
            mine = os.path.join(REPO, H_DIR, FOLDER[harness]) + os.sep
            for names, target in ts_relative(path):
                if names.startswith("type "):
                    continue                                   # a type, erased: no code reached
                if target.startswith(mine):
                    self.assertEqual((target, names), (mine + "adaptor.ts", f"{{ {harness.capitalize()}Adaptor }}"),
                                     rel(path))
                else:                                          # the tools alone
                    self.assertTrue(target.startswith(TOOLS), f"{rel(path)} imports {target}")
        path = part("codex", "hook.py")
        tree = ast.parse(open(path, encoding="utf-8").read())
        for level, module in imports_of(path):
            if level == 0 and module.startswith("integrations."):        # (the tools' counting, as `counting`)
                self.assertTrue(module.startswith(("integrations.",))
                                , f"{rel(path)} imports {module}")
        relative = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level]
        self.assertEqual(sorted((n.level, n.module, [a.name for a in n.names]) for n in relative),
                         [(1, "adaptor", ["CodexAdaptor"])])

    def test_an_adaptor_class_declares_what_it_outputs_and_accepts(self):
        for harness in ("pi", "opencode"):
            source = open(part(harness, "adaptor.ts"), encoding="utf-8").read()
            for field in ("adaptorName", "outputs", "accepts"):
                self.assertRegex(source, rf"static readonly {field} =", harness)
        source = open(part("codex", "adaptor.py"), encoding="utf-8").read()
        for field in ("name", "outputs", "accepts"):
            self.assertRegex(source, rf"\n    {field} = ", "codex")

    def test_only_its_orchestrator_reaches_an_adaptor_s_code(self):
        interface = TOOLS + "adaptor.ts"
        for harness in ("pi", "opencode"):
            mine = os.path.join(REPO, H_DIR, FOLDER[harness]) + os.sep
            adaptor = tuple(mine + n for n in ("adaptor.ts", "to_events.ts", "to_messages.ts"))
            for name in ("setup.ts", "adaptor.ts", "to_events.ts", "to_messages.ts"):
                path = part(harness, name)
                for names, target in ts_relative(path):
                    if target in adaptor and name == "setup.ts":
                        self.assertTrue(names.startswith("type "), f"{rel(path)} imports {names} from the adaptor")
                    if name != "setup.ts":             # the protocol and the adaptor interface, of the tools
                        self.assertTrue(target in adaptor or target in (TOOLS + "protocol.ts", interface,
                                                                        CATALOG_COPY),
                                        f"{rel(path)} imports {target}")
        for name in ("__init__.py", "info.py", "files.py", "transcript.py", "record.py", "terminal.py", "launcher.py",
                     "calls.py"):
            tree = ast.parse(open(part("codex", name), encoding="utf-8").read())
            self.assertFalse([n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
                              and (n.module or "").startswith("adaptor")], name)
        for level, module in imports_of(part("codex", "adaptor.py")):
            if level == 0 and module.startswith("integrations."):
                self.assertEqual(module, "integrations.adaptor")

    def test_a_setup_reaches_only_its_orchestrator(self):
        for harness in ("pi", "opencode"):
            path = part(harness, "setup.ts")
            for names, target in ts_relative(path):
                if not names.startswith("type ") and target != TOOLS + "adaptor.ts":   # loadAdaptor
                    self.assertEqual(target, part(harness, "context_manager.ts"), rel(path))

    def test_a_hook_server_runs_the_hook_its_harness_s_class_names(self):
        from lighthouse.agents.execution import harnesses
        for harness in ("claude", "codex", "antigravity"):
            module, _, cls = harnesses.get(harness).hook.partition(":")
            self.assertEqual(module, f"lighthouse.agents.execution.harnesses.{FOLDER[harness]}.hook")
            self.assertRegex(open(part(harness, "hook.py"), encoding="utf-8").read(), rf"\nclass {cls}\(ProxyHook\)")
        for harness in ("pi", "opencode"):
            self.assertIsNone(harnesses.get(harness).hook)          # inside the harness itself: no hook server


class HookServerTest(unittest.TestCase):
    SERVER = os.path.join(REPO, M_DIR, "relay.py")

    def test_the_hook_server_names_no_harness(self):
        tree = ast.parse(open(self.SERVER, encoding="utf-8").read())
        doc = ast.get_docstring(tree) or ""
        code = open(self.SERVER, encoding="utf-8").read().replace(doc, "")     # the docstring may give examples
        for word in ("codex", "thread-id", "prompt_cache_key", "environment_context", '"input"', "/responses"):
            self.assertNotIn(word, code, word)

    def test_codex_s_context_manager_does_not_know_what_calls_it(self):
        path = part("codex", "hook.py")
        tree = ast.parse(open(path, encoding="utf-8").read())
        modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertFalse(any("hook_server" in m for m in modules), modules)
        self.assertFalse(any(isinstance(n, ast.Import) and any("aiohttp" in a.name for a in n.names)
                             for n in ast.walk(tree)))


def imports_of(path):
    """(level, module) of every import in a Python file; level 0 for absolute."""
    tree = ast.parse(open(path, encoding="utf-8").read(), path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((0, name_of(alias.name)) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield node.level, name_of(node.module or "") if node.level == 0 else (node.module or "")


class LaunchTest(unittest.TestCase):
    def test_every_harness_has_its_launcher_alone(self):
        """Its launcher part, and no launch module beside it (step 20c kept the old one for an agent service of before,
        which step 21's full restart ended)."""
        for harness in HARNESSES:
            self.assertTrue(os.path.exists(part(harness, "launcher.py")), harness)
            self.assertFalse(os.path.exists(part(harness, "launch.py")), harness)

    def test_the_launch_path_names_no_harness(self):
        for name in ("launching.py",):
            path = os.path.join(REPO, H_DIR, name)
            source = open(path, encoding="utf-8").read()
            for harness in HARNESSES:
                self.assertNotRegex(source, rf"\b{harness}\b", f"{rel(path)} names {harness}")

    def test_a_launch_reaches_the_launch_path_and_its_harness_s_facts_alone(self):
        for harness in HARNESSES:
            path = part(harness, "launcher.py")
            for level, module in imports_of(path):
                top = module.split(".")[0]
                if level == 0:
                    if module.startswith("lighthouse.utils."):                              # a library of no layer
                        continue
                    if module == "integrations.relays":       # the relays it starts (hook_servers.py until step 22.5a)
                        continue
                    self.assertNotIn(top, HARNESS_SIDE + AG_SIDE + ("lighthouse",), f"{rel(path)} imports {module}")
                elif level == 1:
                    self.assertIn(module, ("info", "files", "transcript", "record", "terminal"),
                                  f"{rel(path)} imports .{module}")      # its own rules
                else:
                    self.assertIn(module, ("launching", "base"), rel(path))

    def test_ag_imports_nothing_of_the_harness_side(self):
        """ag's command, the `lighthouse` command's part that runs and reaches agents: not the platform's commands (start,
        stop, restart, status: platform.py, supervised.py), the one part of Lighthouse that knows every layer."""
        for path in files("cli", ".py"):
            if os.path.basename(path) in PLATFORM_COMMANDS:
                continue
            for level, module in imports_of(path):
                top = module.split(".")[0]
                self.assertNotIn(top, HARNESS_SIDE + AG_SIDE, f"{rel(path)} imports {module}")   # found, or run
                if top == "lighthouse" and not module.startswith(("lighthouse.agents.settings",   # (its config.toml
                                                                      "lighthouse.agents.model.settings",     # and
                                                                      "lighthouse.core")):    # the home's paths: core's
                    self.assertIn(module, ("lighthouse.agents", "lighthouse.agents.execution",          # (the harnesses'
                                           "lighthouse.agents.execution.harnesses",                   # classes, read by
                                           "lighthouse.agents.execution.harnesses.launching",         # the settings
                                           #                                                         alone: step 20c)
                                           # `lighthouse config`'s commands, in its own process (step 22.6): the
                                           # context side's settings as building.py resolves them
                                           "lighthouse.agents.context.building",
                                           # the agent service's contract and its generated client, over utils/rpc:
                                           # `lighthouse actors` asks it straight (step 22.4b)
                                           "lighthouse.agents.protocols", "lighthouse.utils"), rel(path))
            self.assertNotRegex(open(path, encoding="utf-8").read(), r"integrations[./]harnesses", rel(path))

    def test_every_harness_is_in_ag_s_default_config_by_its_name_alone(self):
        import tomllib
        from lighthouse.cli import config
        from lighthouse.agents.execution import harnesses
        entries = tomllib.loads(config.template())["harnesses"]
        self.assertEqual(sorted(entries), sorted(HARNESSES))
        for harness, entry in entries.items():
            self.assertFalse(set(entry) & {"launcher", "adaptor", "class"}, harness)    # its class: by its name
            h = harnesses.get(harness)
            self.assertEqual(entry, h.defaults, harness)
            spec = h.adaptor
            where, _, export = spec.rpartition(":") if EXT[harness] == ".ts" else \
                (spec.partition(":")[0].replace(".", "/") + ".py", None, spec.partition(":")[2])
            self.assertEqual(os.path.normpath(os.path.join(REPO, where)), part(harness, "adaptor" + EXT[harness]))
            self.assertRegex(open(os.path.join(REPO, where), encoding="utf-8").read(), rf"class {export}\b")

    def test_ag_names_no_harness(self):
        for name in ("main.py", "config.py"):
            path = os.path.join(REPO, "lighthouse", "cli", name)
            source = open(path, encoding="utf-8").read()
            for harness in HARNESSES:
                self.assertNotRegex(source, rf"\b{harness}\b", f"{rel(path)} names {harness}")


if __name__ == "__main__":
    unittest.main()
