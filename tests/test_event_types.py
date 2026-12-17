"""The agent layer's event types, one catalog (DESIGN.md, "Step 20c": the agent layer owns the event types):
lighthouse/agents/model/event_types.py names every type and property; the adaptors, the hooks, the runtime, the reducer,
the view and the built-in policy name them from there, never again by their words; the policy interface re-exports it;
pi's and opencode's TypeScript import a copy generated from it; and the built-in policy declares what it reads."""

import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.model import event_types  # noqa: E402

CATALOG = os.path.join("lighthouse", "agents", "model", "event_types.py")
GENERATED = os.path.join(ROOT, "lighthouse", "agents", "execution", "harnesses", "event_types.gen.ts")
#: What may say a catalog name's words itself (a utility, which imports nothing of Lighthouse): none now.
SAYS_ITS_OWN: set = set()


def _sources():
    for top in ("lighthouse", "ag"):
        for folder, dirs, files in os.walk(os.path.join(ROOT, top)):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules")]
            for name in files:
                if name.endswith(".py"):
                    yield os.path.join(folder, name)


class CatalogTest(unittest.TestCase):

    def test_the_typescript_copy_is_the_catalog_s(self):
        with open(GENERATED, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), event_types.typescript(),
                             "stale: python -m lighthouse.agents.model.event_types --ts > lighthouse/agents/execution/harnesses/event_types.gen.ts")

    def test_no_module_declares_a_catalog_name_again(self):
        """`GROUP = "group"` at a module's top outside the catalog: a second definition of the catalog's GROUP."""
        named = {name: value for name, value in vars(event_types).items()
                 if name.isupper() and isinstance(value, str)}
        found = []
        for path in _sources():
            rel = os.path.relpath(path, ROOT)
            if rel == CATALOG or rel in SAYS_ITS_OWN:
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), path)
            for node in tree.body:                          # a module's names (a class's: another vocabulary's)
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id in named and named[target.id] == node.value.value:
                            found.append(f"{rel}:{node.lineno} {target.id}")
        self.assertEqual(found, [])

    def test_the_records_are_every_type_but_the_conversation_and_what_is_told(self):
        types = set(event_types.CONVERSATION + event_types.TOLD + event_types.HOOK_RECORDS + event_types.HARNESS_FACTS
                    + event_types.RUNTIME_FACTS + event_types.RUNTIME_ACTIONS + event_types.COORDINATION
                    + event_types.PLATFORM_RECORDS)
        self.assertEqual(set(event_types.RECORDS), types - set(event_types.CONVERSATION + event_types.TOLD))
        self.assertEqual(len(event_types.RECORDS), len(set(event_types.RECORDS)))
        self.assertTrue(event_types.is_record("model_call") and event_types.is_record("notes.added"))
        self.assertFalse(event_types.is_record("user_message") or event_types.is_record("environment_update"))

    def test_the_policy_interface_re_exports_it(self):
        from lighthouse.agents.context.interface import event_types as reexported
        for name in ("USER_MESSAGE", "TOOL_CALL", "CHANNEL", "ACTION", "ACTION_EDIT", "GROUP", "ROLE", "RECORDS"):
            self.assertIs(getattr(reexported, name), getattr(event_types, name))

    def test_the_adaptors_make_the_conversation_s_types(self):
        from lighthouse.agents.execution.harnesses.agy import adaptor as agy
        from lighthouse.agents.execution.harnesses.claude import adaptor as claude
        from lighthouse.agents.execution.harnesses.codex import adaptor as codex
        for module in (claude, codex, agy):
            self.assertEqual(module.OUTPUTS, event_types.CONVERSATION)

    def test_the_built_in_policy_takes_catalog_types_and_declares_what_it_reads(self):
        from lighthouse.agents.context.policies.proactive_context_manager.policy import ProactiveContextManager
        known = set(event_types.CONVERSATION + event_types.TOLD)
        self.assertLessEqual({t.name for t in ProactiveContextManager.event_types}, known)
        self.assertEqual(ProactiveContextManager.reads, (event_types.GROUP, event_types.ROLE, event_types.DELIVERED))
        self.assertLessEqual(set(ProactiveContextManager.reads), set(event_types.RECORDS))

    def test_the_built_in_policy_imports_no_harness(self):
        """Its edit tools come from the `action` property the adaptors write (DESIGN.md, "Step 20c")."""
        found = []
        top = os.path.join(ROOT, "lighthouse", "agents", "context", "policies")
        for folder, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), path)
                for node in ast.walk(tree):
                    modules = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                        [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                    found += [f"{os.path.relpath(path, ROOT)}: {m}" for m in modules
                              if m.startswith("lighthouse.agents") and not m.startswith(("lighthouse.agents.model",
                                                                                      "lighthouse.agents.context"))]
        self.assertEqual(found, [])


class EditActionTest(unittest.TestCase):
    """A harness's editing tool, told by its `action` property (the adaptors'), not by its name."""

    def test_a_call_marked_edit_writes_the_file_its_path_names(self):
        from lighthouse.agents.context.policies.proactive_context_manager.read.external_events import is_file_written
        for text in ('Edit({"file_path": "a.csv", "old_string": "x"})', 'write_file({"Path": "a.csv"})',
                     'edit({"path": "a.csv"})', 'write({"filePath": "a.csv"})', 'NotebookEdit({"notebook_path": "a.csv"})'):
            self.assertTrue(is_file_written(text, "a.csv", None, event_types.ACTION_EDIT), text)
            self.assertFalse(is_file_written(text.replace("a.csv", "b.csv", 1), "a.csv", None, event_types.ACTION_EDIT))
        self.assertFalse(is_file_written('Edit({"file_path": "a.csv"})', "a.csv", None, None))      # no action: no edit
        patch = "apply_patch(*** Begin Patch\n*** Update File: a.csv\n@@\n-a\n+b\n*** End Patch)"
        self.assertTrue(is_file_written(patch, "a.csv", None, event_types.ACTION_EDIT))           # no path argument


if __name__ == "__main__":
    unittest.main()
