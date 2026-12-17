"""The panel kit and lighthouse_interface's definition agree: the list of calls and handlers the kit binds and the page
answers -- the protocol's core's (frontend/packages/protocol/src/definition.gen.ts), generated from the definition by
frontend/packages/kit/scripts/gen-kit.mjs -- is the definition's, each call a panel makes (where "both" or "panel") with
its parameters in order and whether a stream answers it, and the kit's TypeScript declarations (lighthouse.d.ts) name each.
A change of the definition fails here until `pnpm gen:kit` is run (CI's `pnpm check:kit` compares every file it
writes)."""

import json
import os
import re
import subprocess
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lighthouse", "sdk"))   # this checkout's interface, not another's

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_interface import definition  # noqa: E402

KIT = os.path.join(ROOT, "frontend", "packages", "kit")
DEFINITION = os.path.join(ROOT, "frontend", "packages", "protocol", "src", "definition.gen.ts")


def camel(s: str) -> str:
    return re.sub(r"_([a-z])", lambda m: m.group(1).upper(), s)


class PanelKitTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(KIT, "lighthouse.d.ts"), encoding="utf-8") as fh:
            self.dts = fh.read()

    def kit(self):
        """The protocol's lists, as node reads them (its TypeScript's types stripped), as the kit has them:
        {PROTOCOL, CALLS: {name: [where, params, stream]}, HANDLERS: {name: [as, key, params, answers]}, SYSTEM}."""
        if not shutil.which("node"):
            self.skipTest("no node here")
        script = ("const m = await import(process.argv[1]);"
                  "const calls = (t) => Object.fromEntries(Object.entries(t).map(([n, c]) => [n, [c.where, c.params, c.stream]]));"
                  "console.log(JSON.stringify({ PROTOCOL: m.PROTOCOL, CALLS: calls(m.CALLS), SYSTEM: calls(m.SYSTEM),"
                  " HANDLERS: Object.fromEntries(Object.entries(m.HANDLERS).map(([n, h]) => [n, [h.as, h.key, h.params, h.answers]])) }));")
        out = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script,
                              DEFINITION], capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_its_calls_are_the_definitions_a_panel_makes(self):
        got = self.kit()
        self.assertEqual(got["PROTOCOL"], "%d.%d" % definition.PROTOCOL)
        want = {c.name: [c.where, list(c.params), c.stream] for c in definition.CALLS.values()
                if c.where != definition.BACKEND}
        self.assertEqual(got["CALLS"], want)

    def test_the_system_tier_apart_and_declared_apart(self):
        """The system tier's calls (definition.SYSTEM): the kit's SYSTEM (`lighthouse.system`), declared in
        lighthouse-system.d.ts alone -- none of those of its own in lighthouse.d.ts, which no first party app needs."""
        want = {c.name: [c.where, list(c.params), c.stream] for c in definition.SYSTEM.values()
                if c.where != definition.BACKEND}
        self.assertEqual(self.kit()["SYSTEM"], want)
        with open(os.path.join(KIT, "lighthouse-system.d.ts"), encoding="utf-8") as fh:
            system_dts = fh.read()
        parts = dict(re.findall(r"\n  readonly (\w+): \{\n(.*?)\n  \};", system_dts, re.S))
        public = dict(re.findall(r"\n  readonly (\w+): \{\n(.*?)\n  \};", self.dts, re.S))
        for c in definition.SYSTEM.values():
            if c.where == definition.BACKEND:
                continue                   # (1.14: a backend's alone -- the coordinate calls -- no panel's to declare)
            part, what = c.name.split(".")
            with self.subTest(call=c.name):
                self.assertRegex(parts.get(part, ""), rf"(?m)^\s+{camel(what)}\(")
                if c.name not in definition.CALLS:
                    self.assertNotRegex(public.get(part, ""), rf"(?m)^\s+{camel(what)}\(")
        self.assertNotIn("system", public)

    def test_its_handlers_are_the_panels(self):
        got = self.kit()["HANDLERS"]
        want = {h.name: list(h.params) for h in definition.HANDLERS.values()
                if h.where in (definition.PANEL, definition.BOTH)}
        self.assertEqual({n: h[2] for n, h in got.items()}, want)

    def test_its_declarations_name_each(self):
        self.assertIn('export type LighthouseProtocol = "%d.%d";' % definition.PROTOCOL, self.dts)
        parts = dict(re.findall(r"\n  readonly (\w+): \{\n(.*?)\n  \};", self.dts, re.S))
        for c in definition.CALLS.values():
            if c.where == definition.BACKEND:
                continue
            part, what = c.name.split(".")
            with self.subTest(call=c.name):
                self.assertRegex(parts.get(part, ""), rf"(?m)^\s+{camel(what)}\(", c.name)


if __name__ == "__main__":
    unittest.main()
