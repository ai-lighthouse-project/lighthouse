"""The module-level API: exports, the contract, a policy under a Manager, paths."""

import inspect
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import connection  # noqa: E402
import lighthouse.agents.context.manager  # noqa: E402
import codex_items as codex  # noqa: E402
from lighthouse.agents.context.manager import Manager  # noqa: E402
from lighthouse.agents.context.policies.proactive_context_manager import ProactiveContextManager, ProactiveContextManagerConfig  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.context.interface import LLM, ContextManager, Event, EventType, Property  # noqa: E402
from lighthouse.agents.context.interface.event_types import USER_MESSAGE  # noqa: E402
from lighthouse.agents.context.interface import Context, Policy  # noqa: E402
from channels import CHANNEL, ch, on  # noqa: E402


class ApiTest(unittest.TestCase):
    def test_exports(self):
        from lighthouse.agents.context import interface as ag_interface     # the contract defines no event type
        for name in ("TYPES", "USER_MESSAGE", "ENVIRONMENT_UPDATE_TYPE", "context_stream"):
            self.assertFalse(hasattr(ag_interface, name), name)

    def test_signatures(self):
        def params(f):
            return [p for p in inspect.signature(f).parameters if p != "self"]
        self.assertEqual(params(Manager.init), ["gatherer_id", "event_types"])
        self.assertEqual(params(Manager.add_event_type), ["gatherer_id", "event_type"])
        self.assertEqual(params(Manager.insert), ["gatherer_id", "event"])
        self.assertEqual(params(Manager.locate), ["gatherer_id", "event_id", "properties"])
        self.assertEqual(params(Manager.read), ["gatherer_id", "row_id", "properties"])
        self.assertEqual(params(Manager.event_types), ["gatherer_id"])

    def test_db_path(self):
        groups = os.path.join(paths.HOME, "groups")                           # ~/.lighthouse/groups, or LIGHTHOUSE_HOME's
        self.assertEqual(paths.TRACE_DIR, groups)
        saved = paths.TRACE_DIR, paths.HOME
        with tempfile.TemporaryDirectory() as tmp:                               # one log and one context database a
            paths.HOME = tmp                                                     # home, every group's (step 21)
            paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
            try:
                self.assertEqual(lighthouse.agents.context.store.paths.db_path("a/b c"), os.path.join(tmp, "agents", "context.db"))
                self.assertEqual(lighthouse.agents.context.store.paths.log_db(), os.path.join(tmp, "log.db"))
                self.assertEqual(paths.group_dir("a/b c"), os.path.join(tmp, "groups", "a_b_c"))
            finally:
                paths.TRACE_DIR, paths.HOME = saved

    def test_logs_follow_the_groups(self):
        saved = paths.TRACE_DIR
        try:
            paths.TRACE_DIR = os.path.join("/elsewhere", "groups")                # as the store's tests do
            self.assertEqual(paths.server_log("a/b"), "/elsewhere/agents/logs/groups/a_b/server.log")
        finally:
            paths.TRACE_DIR = saved

    def test_events(self):
        t = EventType("user.message")
        self.assertEqual(EventType("user.message"), t)          # a value
        self.assertEqual(EventType("x"), EventType("x", ()))
        self.assertNotEqual(EventType("x", (Property("c"),)), EventType("x"))   # its properties are part of it
        self.assertIsNone(t.id)
        self.assertEqual(EventType("user.message", id=4), t)                  # the id is not identity
        e = Event(4, {"a": 1})
        self.assertEqual((e.type_id, e.payload, e.id, e.tokens, e.properties), (4, {"a": 1}, None, None, {}))
        with self.assertRaises(Exception):
            t.name = "other"                                                  # frozen


class Recorder(ContextManager):
    """A second implementation: a type table per gatherer; reads newest first."""
    name = "recorder"

    def __init__(self):
        self.seen, self.types = {}, {}

    def init(self, gatherer_id, event_types=()):
        for t in event_types:
            self.add_event_type(gatherer_id, t)

    def add_event_type(self, gatherer_id, event_type):
        table = self.types.setdefault(gatherer_id, {})
        if event_type.name not in table:
            table[event_type.name] = EventType(event_type.name, event_type.properties, id=len(table) + 1)
        return table[event_type.name].id

    def insert(self, gatherer_id, event):
        key = (gatherer_id, event.properties.get(CHANNEL))
        self.seen.setdefault(key, []).append(event)
        return len(self.seen[key])

    def locate(self, gatherer_id, event_id, *, properties=None):
        for n, e in enumerate(self.seen.get((gatherer_id, (properties or {}).get(CHANNEL)), []), 1):
            if e.id == event_id:
                return n
        return None

    def read(self, gatherer_id, row_id, *, properties=None):
        return [e.payload for e in reversed(self.seen.get((gatherer_id, (properties or {}).get(CHANNEL)), [])[:row_id])]

    def event_types(self, gatherer_id):
        return list(self.types.get(gatherer_id, {}).values())


class RecorderPolicy(Policy):
    """A second policy, over the real store: the history newest first, up to
    the event the read responds to. Keeps no tables of its own."""
    name = "recorder"

    def read(self, conn, read):
        from lighthouse.agents.context.store import operations as store
        rows = [r for r in store.rows(conn, match=read.properties) if r.row_id <= read.row_id]
        return Context([r.payload for r in reversed(rows)],
                       [store.Ref(row_id=r.row_id) for r in reversed(rows)], basis="newest-first")


class ContractTest(unittest.TestCase):
    def test_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            ContextManager()

    def test_abstract_methods(self):
        self.assertEqual(ContextManager.__abstractmethods__, {"insert", "locate", "read", "event_types", "add_event_type"})

        class OnlyInsert(ContextManager):
            def insert(self, gatherer_id, event):
                return None

        with self.assertRaises(TypeError):
            OnlyInsert()

    def test_init_defaults_to_nothing(self):
        class Minimal(Recorder):
            init = ContextManager.init

        self.assertIsNone(Minimal().init("s"))
        self.assertIsNone(Minimal().init("s", [EventType("x")]))

    def test_the_interface_imports_nothing_from_the_package(self):
        """Nothing of the context side; event.py its declarations' classes from the agent layer's model alone, beside the
        standard types they declare (step 22: the model imports the standard library alone, tests/test_layers.py)."""
        import ast
        import lighthouse.agents.context.interface.context_manager as mod
        import lighthouse.agents.context.interface.event as ev
        for module, allowed in ((mod, {"abc", "typing", "event"}),
                                (ev, {"dataclasses", "typing", "lighthouse.agents.model.type_declaration"})):
            tree = ast.parse(open(module.__file__).read())
            imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            self.assertEqual(imported, allowed, module.__name__)
            outside = [n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.level > 1]
            self.assertEqual(outside, [], module.__name__)

    def test_the_manager_matches_the_contract(self):
        for method in ("init", "add_event_type", "insert", "locate", "read", "event_types"):
            self.assertEqual(inspect.signature(getattr(Manager, method)),
                             inspect.signature(getattr(ContextManager, method)), method)

    def test_tokenizer_is_abstract_and_pluggable(self):
        from lighthouse.agents.context.interface import Tokenizer
        from lighthouse.agents.context.models import Tiktoken
        with self.assertRaises(TypeError):
            Tokenizer()
        self.assertGreater(Tiktoken().count("hello world"), 0)
        self.assertEqual(Tiktoken().count(""), 0)

        class Fixed(Tokenizer):
            def count(self, text):
                return 7

        self.assertEqual(Manager(ProactiveContextManager(codex.FORMAT, None, tokenizer=Fixed())).tokenizer.count("anything"), 7)


class NoLLM(LLM):
    def complete(self, prompt, **kw):
        return ""


class ManagerTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(connection.release)      # this thread's connections to the test's homes: their files closed
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR
        paths.TRACE_DIR = os.path.join(self.tmp.name, "groups")

    def tearDown(self):
        paths.TRACE_DIR = self.saved
        self.tmp.cleanup()

    def test_any_policy_runs_under_a_manager(self):
        m = Manager(RecorderPolicy())                                    # no registry: the policy itself
        t = EventType("t", (Property(CHANNEL),))
        m.init("s", [t])
        m.insert("s", on(Event(1, {"a": 1}, id="a"), "c"))
        m.insert("s", on(Event(1, {"b": 2}, id="b"), "c"))
        self.assertEqual(m.read("s", 2, properties=ch("c")), [{"b": 2}, {"a": 1}])
        self.assertEqual(m.read("s", 1, properties=ch("c")), [{"a": 1}])            # this one uses the event
        self.assertEqual(m.locate("s", "b", properties=ch("c")), 2)
        self.assertEqual(m.event_types("s"), [t])
        self.assertEqual(m.event_types("s")[0].id, 1)

    def test_the_manager_gives_the_policy_what_it_was_not_given(self):
        m = Manager(ProactiveContextManager(codex.FORMAT, NoLLM(), ProactiveContextManagerConfig(gatherer_guide="")))
        self.assertIs(m.policy.tokenizer, m.tokenizer)                   # the tokenizer events are counted with
        self.assertIsNotNone(m.policy.gatherers)                             # and a way to open a gatherer's store
        t = EventType("mine")
        m.init("s", [t])                                                 # after the policy's eight
        self.assertEqual(m.add_event_type("s", EventType("notice")), 10)
        row = m.insert("s", on(Event(1, {"a": 1}, id="1"), "c"))   # 1 = user_message
        self.assertEqual(row, 1)
        self.assertEqual(m.read("s", row, properties=ch("c")), [{"a": 1}])
        self.assertEqual([x.id for x in m.event_types("s")], [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])

    def test_a_codex_item_reaches_the_manager_as_its_event(self):
        rec = Recorder()
        m = codex.CodexItems(rec)
        m.init("s")
        item = {"type": "function_call", "id": "fc_1", "name": "exec_command"}
        m.insert("s", item, channel_id="c")
        e, = rec.seen[("s", "c")]
        self.assertEqual((e.type_id, e.payload, e.id, e.tokens),
                         (rec.types["s"]["tool_call"].id, item, "fc_1", None))


class StandardTypesTest(unittest.TestCase):
    """Step 22: the standard event types are the agent layer's catalog's (lighthouse/agents/model/standard_types.py), and a
    policy takes them from the interface -- the built-in policy's own the same objects, in the order that gives every
    database its type ids."""

    def test_the_interface_gives_them_and_the_built_in_registers_them(self):
        from lighthouse.agents.context.interface import event_types as catalog
        from lighthouse.agents.context.policies.proactive_context_manager import events
        from lighthouse.agents.model import standard_types
        self.assertIs(catalog.EVENT_TYPES, standard_types.EVENT_TYPES)
        self.assertIs(events.EVENT_TYPES, catalog.EVENT_TYPES)
        self.assertIs(ProactiveContextManager.event_types, catalog.EVENT_TYPES)
        self.assertEqual([t.name for t in catalog.EVENT_TYPES],
                         ["user_message", "agent_message", "tool_call", "tool_output", "context", "environment_update",
                          "context_stream", "agent_reasoning"])          # ids 1-8 in every database: never reordered
        self.assertEqual(catalog.CHANNEL_PROPERTY, Property("channel", False, True))    # identifying
        self.assertEqual((catalog.CWD_PROPERTY, catalog.SOURCE_PROPERTY), (Property("cwd"), Property("poller")))
        for t in catalog.EVENT_TYPES:
            outside = t.name in (catalog.ENVIRONMENT_UPDATE, catalog.CONTEXT_STREAM)
            self.assertEqual(t.properties[0], catalog.CHANNEL_PROPERTY, t.name)
            self.assertEqual(catalog.SOURCE_PROPERTY in t.properties, outside, t.name)
        from lighthouse.agents.context.interface import EventType as InterfaceEventType
        self.assertIs(InterfaceEventType, standard_types.EventType)


class ToolkitTest(unittest.TestCase):
    def test_the_toolkit_alone_by_its_name(self):
        """The toolkit is lighthouse.agents.context.policies.toolkit; its name before step 22 (policies.tools), kept for
        a plugin until step 22.5b's full restart, is gone -- and the config and the policy say `type_groups` alone."""
        import importlib
        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module("lighthouse.agents.context.policies.tools")
        from lighthouse.agents.context.policies.proactive_context_manager import ProactiveContextManager
        from lighthouse.agents.context.policies.proactive_context_manager.config import ProactiveContextManagerConfig
        self.assertFalse(hasattr(ProactiveContextManager, "groups"))
        self.assertFalse(hasattr(ProactiveContextManagerConfig, "groups"))

if __name__ == "__main__":
    unittest.main()
