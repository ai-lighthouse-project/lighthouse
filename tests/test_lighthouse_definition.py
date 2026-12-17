"""The `lighthouse` object's definition (lighthouse/sdk/lighthouse_interface/definition.py): well formed, its
schema JSON, every capability it names one the manifest knows -- and the typed module generated from it (calls.py, by
`python -m lighthouse_app.generate`) what it makes now, as `pnpm check:kit` holds the panel kit to it."""

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lighthouse", "sdk"))   # this checkout's library, not another's
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_app import calls, generate  # noqa: E402
from lighthouse_app.parts import SDK_NAMES  # noqa: E402
from lighthouse_interface import definition, manifest  # noqa: E402


class DefinitionTest(unittest.TestCase):
    def test_well_formed_and_its_schema_json(self):
        definition.check()
        got = json.loads(json.dumps(definition.schema()))
        self.assertEqual(got["protocol"], "%d.%d" % definition.PROTOCOL)
        self.assertIn("agents.send", got["calls"])
        self.assertEqual(got["calls"]["agents.send"]["params"]["required"], ["channel", "text"])

    def test_every_capability_named_is_one_an_app_can_ask(self):
        named = {c.capability for c in definition.CALLS.values() if c.capability}
        self.assertLessEqual(named, set(manifest.CAPABILITIES) | {"notify", "docs", "actors"})

    def test_the_ui_is_the_panels_alone(self):
        for call in definition.CALLS.values():
            self.assertEqual(call.name.startswith("ui."), call.where == definition.PANEL, call.name)


class GeneratedTest(unittest.TestCase):
    def test_calls_py_is_what_the_definition_makes(self):
        with open(generate.OUT, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), generate.module_text(),
                             "lighthouse_app/calls.py is stale: run `python -m lighthouse_app.generate`")
        self.assertEqual(generate.main(["--check"]), 0)

    def test_each_call_a_typed_method_with_the_definition_s_doc(self):
        import inspect
        import typing
        for c in definition.CALLS.values():
            if c.where == definition.PANEL:
                continue
            part, what = c.name.split(".", 1)
            cls = getattr(calls, "Here" + part.capitalize())
            fn = getattr(cls, what)
            with self.subTest(call=c.name):
                # (a parameter by the SDK's name: `agent` for the wire's `channel` -- parts.SDK_NAMES)
                names = [SDK_NAMES.get(p.rstrip("?"), p.rstrip("?")) for p in c.params]
                self.assertEqual(list(inspect.signature(fn).parameters)[1:], names)
                hints = typing.get_type_hints(fn)
                self.assertIn("return", hints)
                for name in names:
                    self.assertIn(name, hints)
                self.assertIn((c.doc or c.name).split()[0], fn.__doc__)
        for name in generate.UNBOUND:                       # the app's own: on the unbound object too
            part, what = name.split(".")
            self.assertTrue(callable(getattr(getattr(calls, "Lighthouse" + part.capitalize()), what)))

    def test_a_stale_module_is_caught(self):
        import tempfile
        from unittest import mock
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as fh:
            fh.write(generate.module_text().replace("def send(", "def sent("))
        self.addCleanup(os.remove, fh.name)
        with mock.patch.object(generate, "OUT", fh.name):
            self.assertEqual(generate.main(["--check"]), 1)


if __name__ == "__main__":
    unittest.main()
