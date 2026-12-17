"""The agent layer's parts as the agent service holds them (DESIGN.md, "Step 22: the agent layer by its parts"; "As built
(22.4a)"): each part's interface (lighthouse/agents/protocols/execution.py, organization.py, knowledge.py) and what
satisfies it -- the runtime's registry and its table of calls (runtime/part.py), organization's and knowledge's tables
(organization/part.py, knowledge/part.py), organization's classes -- held to one another: every call the interface
declares is there, nothing more, each taking the parameters the interface says (their names, kinds and which have a
default). The tables are looked up as each call is made, so pyright cannot hold them to their Protocols: this does."""

import inspect
import os
import sys
import typing
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.knowledge.part import KNOWN, Known  # noqa: E402
from lighthouse.agents.organization import groups, reach  # noqa: E402
from lighthouse.agents.organization.part import ORGANIZED, Organized  # noqa: E402
from lighthouse.agents.protocols import execution, knowledge, organization  # noqa: E402
from lighthouse.agents.execution.runtime.part import RUNTIME, Runtimes  # noqa: E402
from lighthouse.agents.execution.runtime.registry import Sessions  # noqa: E402


def _members(protocol):
    """{name: its function (a property's getter)} of what `protocol` declares, its bases' Protocols' too."""
    out = {}
    for klass in reversed(protocol.__mro__):
        if klass in (object, typing.Protocol, typing.Generic) or not getattr(klass, "_is_protocol", False):
            continue
        for name, value in vars(klass).items():
            if name.startswith("_"):
                continue
            if isinstance(value, property):
                out[name] = value.fget
            elif callable(value):
                out[name] = value
    return out


def _shape(fn, drop_self=True):
    """[(name, kind, whether it has a default)] of `fn`'s parameters."""
    params = list(inspect.signature(fn).parameters.values())
    if drop_self and params and params[0].name == "self":
        params = params[1:]
    return [(p.name, p.kind, p.default is not inspect.Parameter.empty) for p in params]


class InterfacesTest(unittest.TestCase):
    def assertSatisfies(self, protocol, table, attributes=()):
        """Every call of `protocol` in `table` ({name: (module, attribute)}) and nothing more, each taking what the
        Protocol says; `attributes`: names that are values, not calls."""
        declared = _members(protocol)
        self.assertEqual(set(table), set(declared), protocol.__name__)
        for name, fn in declared.items():
            module, attribute = table[name]
            got = getattr(module, attribute)
            if name in attributes:
                continue
            target = got.__init__ if inspect.isclass(got) else got
            self.assertEqual(_shape(target), _shape(fn), f"{protocol.__name__}.{name}: {module.__name__}.{attribute}")

    def test_knowledge(self):
        self.assertSatisfies(knowledge.Knowledge, Known.CALLS)
        self.assertIs(KNOWN.events, Known.CALLS["events"][0].events)          # looked up as asked: the function itself

    def test_organization(self):
        self.assertSatisfies(organization.Organization, Organized.CALLS)
        self.assertIs(ORGANIZED.group_changes, groups.Groups)

    def test_the_runtime(self):
        self.assertSatisfies(execution.Runtime, Runtimes.CALLS, attributes=("HARNESSES", "PERMISSION_MODES", "TERMINALS"))
        self.assertIsInstance(RUNTIME.HARNESSES, tuple)

    def test_classes_as_they_stand(self):
        """The runtime's registry is Execution (Started too), organization's Groups GroupChanges and its Reacher
        Reaching: each method the Protocol declares is the class's, taking what it says."""
        for protocol, klass in ((execution.Execution, Sessions), (organization.GroupChanges, groups.Groups),
                                (organization.Reaching, reach.Reacher)):
            for name, fn in _members(protocol).items():
                if protocol is organization.Reaching and name in ("started", "records"):     # set in its __init__
                    self.assertIn(name, inspect.signature(klass.__init__).parameters, name)
                    continue
                got = inspect.getattr_static(klass, name)
                if isinstance(got, property):
                    continue
                if isinstance(got, staticmethod):
                    self.assertEqual(_shape(got.__func__, drop_self=False), _shape(fn), f"{klass.__name__}.{name}")
                    continue
                self.assertEqual(_shape(got), _shape(fn), f"{klass.__name__}.{name}")

    def test_a_patched_call_is_the_one_made(self):
        """A call is the module's own, looked up as it is made: a test that patches the module patches it here."""
        from unittest import mock
        from lighthouse.agents.execution.runtime import sessions
        with mock.patch.object(sessions, "available", return_value=["x"]):
            self.assertEqual(RUNTIME.available(), ["x"])
        with mock.patch.object(sessions, "TERMINALS", False):
            self.assertFalse(RUNTIME.TERMINALS)


if __name__ == "__main__":
    unittest.main()
