"""The `lighthouse` interface as data (lighthouse/platform/protocols/, its README.md): its data files well formed and
agreeing with one another and with the Python that reads them; each call's version pinned by the recorded schemas; and
the test vectors -- the bar any implementation passes -- passed by this Python: the capability check, the manifest's
reader (and, case by case, whether its JSON Schema alone refuses it), when a schedule is due, the wire's codecs and
links."""

import base64
import dataclasses
import glob
import io
import json
import os
import sys
import tomllib
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_interface first (lighthouse/sdk)
from lighthouse_interface import (capabilities, contributions, definition, errors, frames, links,  # noqa: E402
                               manifest, protocol, read_data, read_vectors, schedules)
from lighthouse_interface.errors import LighthouseError  # noqa: E402
from lighthouse.agents.model import actor_guide  # noqa: E402

try:
    import jsonschema
except ImportError:                                         # (litellm brings it; the checks that need it are skipped)
    jsonschema = None

RECORDED = os.path.join(ROOT, "tests", "lighthouse_schema")


def unb64(v):
    """A vector's value with each {"$base64": ...} its bytes."""
    if isinstance(v, dict):
        if set(v) == {"$base64"}:
            return base64.b64decode(v["$base64"])
        return {k: unb64(x) for k, x in v.items()}
    if isinstance(v, list):
        return [unb64(x) for x in v]
    return v


def version(text: str):
    return tuple(int(x) for x in text.split("."))


class DataTest(unittest.TestCase):
    def validator(self, name: str):
        if jsonschema is None:
            self.skipTest("no jsonschema here")
        schema = read_data(name)
        jsonschema.Draft202012Validator.check_schema(schema)
        return jsonschema.Draft202012Validator(schema)

    def test_the_definition_is_what_its_schema_says(self):
        errs = list(self.validator("definition.schema.json").iter_errors(definition.DEFINITION))
        self.assertEqual([f"{'/'.join(map(str, e.path))}: {e.message}" for e in errs], [])
        definition.check()

    def test_the_manifest_s_schema_is_one(self):
        self.validator("manifest.schema.json")

    def test_each_version_s_calls_are_those_recorded_for_it(self):
        """A call's `since` (and a parameter's `params_since`) pinned by tests/lighthouse_schema: the definition as of each
        recorded version is that version's record, name for name."""
        for path in sorted(glob.glob(os.path.join(RECORDED, "*.json"))):
            with open(path) as fh:
                recorded = json.load(fh)
            v = version(recorded["protocol"])
            for kind, defined in (("calls", definition.CALLS), ("handlers", definition.HANDLERS)):
                with self.subTest(version=recorded["protocol"], kind=kind):
                    then = {n: x for n, x in defined.items() if version(x.since) <= v}
                    self.assertEqual(set(then), set(recorded[kind]))
                    for name, x in then.items():
                        params = {p.rstrip("?") for p in x.params
                                  if version(x.params_since.get(p.rstrip("?"), x.since)) <= v}
                        self.assertEqual(params, set(recorded[kind][name]["params"]["properties"]), name)

    def test_the_capabilities_are_one_list(self):
        """capabilities.json, the manifest's schema, the Python reader's Capabilities and the definition name the same
        capabilities, of the same kinds, the system tier's the same."""
        table = read_data("capabilities.json")["capabilities"]
        in_schema = manifest.SCHEMA["$defs"]["capabilities"]["properties"]
        self.assertEqual(list(table), [k for k in in_schema if k not in manifest.CAPABILITY_NAMES])
        # (1.24) a name now: in the schema, naming a capability that has its name before (deprecated there)
        self.assertEqual(list(manifest.CAPABILITY_NAMES), [k for k in in_schema if k not in table])
        for now, before in manifest.CAPABILITY_NAMES.items():
            self.assertIn(before, table)
            self.assertTrue(in_schema[before].get("deprecated"), before)
            self.assertEqual(in_schema[now]["type"], in_schema[before]["type"], now)
        self.assertEqual(set(table), {f.name for f in dataclasses.fields(manifest.Capabilities)})
        for name, c in table.items():
            self.assertEqual(c["value"], in_schema[name]["type"], name)
        self.assertEqual(tuple(n for n, c in table.items() if c["tier"] == "system"), definition.SYSTEM_CAPABILITIES)
        self.assertEqual(capabilities.FIRST_PARTY_ONLY, definition.SYSTEM_CAPABILITIES)
        public = {c.capability for c in definition.CALLS.values() if c.capability}
        self.assertLessEqual(public, {n for n, c in table.items() if c["tier"] == "public"})
        self.assertEqual({c.capability for c in definition.SYSTEM.values()}, set(definition.SYSTEM_CAPABILITIES))

    def test_the_error_kinds_are_the_definition_s(self):
        self.assertEqual(set(errors.KINDS), set(definition.ERRORS))
        for kind, cls in errors.KINDS.items():
            self.assertIs(errors.error(kind, "x").__class__, cls)
        self.assertIsInstance(errors.error("a_newer_kind", "x"), LighthouseError)

    def test_the_reader_s_tables_are_the_schema_s(self):
        top = manifest.SCHEMA["properties"]
        self.assertEqual(manifest.INSTANCES, tuple(top["instances"]["enum"]))
        self.assertEqual(manifest.ON_TASK, tuple(top["on_task"]["enum"]))
        self.assertEqual(set(manifest.OFFERS), set(top["offer"]["enum"]))
        self.assertEqual(set(manifest.OFFERS.values()) | {manifest.ALL}, set(manifest.ACCESS))   # (1.13: "all", no older name)
        self.assertEqual(set(manifest.HOST_PROPERTY_NAMES),
                         set(manifest.SCHEMA["$defs"]["event_property_name"]["allOf"][1]["not"]["enum"]))
        self.assertIn("open-file", manifest.INTENTS)


class CapabilityVectorsTest(unittest.TestCase):
    def test_each_case(self):
        vectors = read_vectors("capabilities.json")
        self.assertGreater(len(vectors["cases"]), 50)
        for case in vectors["cases"]:
            with self.subTest(case["about"]):
                m = manifest.parse(case["manifest"])
                try:
                    capabilities.check(m, case["call"], unb64(case["args"]), case["attached"], case["side"],
                                       case["first_party"])
                    got = "allowed"
                except LighthouseError as exc:
                    got = exc.kind
                self.assertEqual(got, case["result"])
                if got == "refused":                        # `refusal` says it, in words; None otherwise
                    self.assertTrue(capabilities.refusal(m, case["call"], unb64(case["args"]), case["attached"],
                                                         case["side"], case["first_party"]))

    def test_each_install(self):
        for case in read_vectors("capabilities.json")["install"]:
            with self.subTest(case["about"]):
                refusal = capabilities.install_refusal(manifest.parse(case["manifest"]), case["first_party"])
                self.assertEqual("allowed" if refusal is None else "refused", case["result"])

    def test_the_typescript_check_knows_the_manifest_s_types_as_this_does(self):
        """The protocol's check in TypeScript (frontend/packages/protocol/src/capabilities.ts, passing these vectors
        in its own tests) names the context types and the host's records as the manifest's reader does."""
        import re
        with open(os.path.join(ROOT, "frontend", "packages", "protocol", "src", "capabilities.ts")) as fh:
            ts = fh.read()
        for name, python in (("CONTEXT_TYPES", manifest.CONTEXT_TYPES), ("HOST_RECORDS", manifest.HOST_RECORDS)):
            listed = re.search(rf"export const {name} = \[(.*?)\] as const", ts, re.S)
            self.assertIsNotNone(listed, name)
            self.assertEqual(tuple(re.findall(r'"([a-z_]+)"', listed.group(1))), tuple(python), name)


class ManifestVectorsTest(unittest.TestCase):
    def test_each_case(self):
        schema = None
        if jsonschema is not None:
            schema = jsonschema.Draft202012Validator(read_data("manifest.schema.json"))
        cases = read_vectors("manifest.json")["cases"]
        self.assertTrue(any("accepted" in c for c in cases) and any(c.get("by") == "rule" for c in cases))
        for case in cases:
            with self.subTest(case["about"]):
                data = tomllib.loads("\n".join(case["toml"]) + "\n")
                in_schema = None if schema is None else not list(schema.iter_errors(data))
                if "accepted" in case:
                    self.assertEqual(manifest.parse(data).to_dict(), case["accepted"])
                    self.assertIn(in_schema, (True, None), "the schema refuses what is accepted")
                    continue
                with self.assertRaises(manifest.ManifestError) as ctx:
                    manifest.parse(data)
                self.assertEqual(str(ctx.exception).split(": ", 2)[1], case["refused"])
                if in_schema is not None:
                    self.assertEqual(in_schema, case["by"] == "rule",
                                     "by the schema: it refuses it; by a rule: it lets it pass")


class ContributionVectorsTest(unittest.TestCase):
    """(1.4) A menu's `when` at a point, and a command's target there, as vectors/contributions.json pins them."""

    def test_each_when(self):
        cases = read_vectors("contributions.json")["when"]
        self.assertTrue(any(c.get("refused") for c in cases) and any(c.get("holds") for c in cases))
        for case in cases:
            with self.subTest(case["about"]):
                why = contributions.when_refusal(case["when"], case["point"])
                if case.get("refused"):
                    self.assertTrue(why)
                    continue
                self.assertEqual(why, "")
                self.assertEqual(contributions.holds(case["when"], case["facts"]), case["holds"])

    def test_each_target(self):
        for case in read_vectors("contributions.json")["targets"]:
            with self.subTest(case["about"]):
                if case.get("result") == "invalid":
                    with self.assertRaises(errors.Invalid):
                        contributions.target_of(case["point"], case["target"])
                else:
                    self.assertEqual(contributions.target_of(case["point"], case["target"]), case["given"])

    def test_the_points_are_the_manifest_s(self):
        """The [[menus]] entries' `on` the schema takes are the points with a menu; each point's facts typed."""
        self.assertEqual(tuple(manifest.SCHEMA["$defs"]["menu"]["properties"]["on"]["enum"]), contributions.MENU_POINTS)
        for p in contributions.POINTS.values():
            for kind in (*p.facts.values(), *p.target.values()):
                self.assertIn(kind, ("string", "integer", "number", "boolean", "array", "object"), p.name)
        self.assertNotIn("palette", contributions.MENU_POINTS)
        self.assertEqual(manifest.SYSTEM_SLOTS, ("side", "overlay", "corner", "new_tab", "agent"))


class ScheduleVectorsTest(unittest.TestCase):
    def test_each_case(self):
        def fail(key, why):
            raise AssertionError(f"{key}: {why}")
        for case in read_vectors("schedules.json")["cases"]:
            with self.subTest(case["about"]):
                s = schedules.parse(case["schedule"], 0, fail)
                self.assertEqual((s.last(case["now"]), s.next(case["now"]), schedules.describe(s)),
                                 (case["last"], case["next"], case["said"]))


class WireVectorsTest(unittest.TestCase):
    def setUp(self):
        self.vectors = read_vectors("wire.json")

    def test_each_message_goes_as_its_line_and_blob_and_back(self):
        for case in self.vectors["messages"]:
            with self.subTest(case["about"]):
                message = unb64(case["message"])
                blob = unb64(case.get("blob")) or b""
                wire = case["line"].encode("utf-8") + b"\n" + blob
                self.assertEqual(protocol.encode(message), wire)
                self.assertEqual(protocol.read_message(io.BytesIO(wire)), message)

    def test_each_frame_and_a_stream_of_them_however_cut(self):
        whole = []
        for case in self.vectors["frames"]:
            with self.subTest(case["about"]):
                head, data, wire = case["head"], unb64(case["data"]), unb64(case["wire"])
                self.assertEqual(frames.encode(head, data), wire)
                self.assertEqual(frames.decode(wire), [(head, data)])
                whole.append((head, data))
        stream = unb64(self.vectors["frames_stream"])
        for cut in range(len(stream) + 1):
            r = frames.Reader()
            self.assertEqual(r.feed(stream[:cut]) + r.feed(stream[cut:]), whole)
            self.assertEqual(r.rest, 0)

    def test_links(self):
        got = self.vectors["links"]
        for case in got["parse"]:
            h = links.parse(case["href"])
            self.assertEqual(None if h is None else {"app": h.app, "path": h.path, "part": h.part,
                                                     "instance": h.instance}, case["result"], case["href"])
        for case in got["match"]:
            self.assertEqual(links.form(case["form"]).match(case["path"]), case["values"], case)
        for bad in got["bad_forms"]:
            with self.assertRaises(ValueError, msg=bad):
                links.form(bad)
        for case in got["href"]:
            self.assertEqual(links.href(case["app"], case["path"], case["part"], case["instance"]), case["href"])
        for case in got["actors"]:
            self.assertEqual(links.actor_id(case["href"]), case["id"], case["href"])
        for case in got["actor_href"]:
            self.assertEqual(links.actor_href(case["id"]), case["href"])
            self.assertEqual(links.actor_id(case["href"]), case["id"])
            # the agent layer's own copy, which hands agents each actor's link (it imports no lighthouse_interface)
            self.assertEqual(actor_guide.actor_link(case["id"]), case["href"])
        for case in got["panes"]:
            self.assertEqual(links.pane_href(case["app"], case["instance"]), case["href"])
            h = links.parse(case["href"])
            self.assertEqual((h.app, h.path, h.instance), (case["app"], "", case["instance"]))
        for case in got["folders"]:
            self.assertEqual(links.folder_path(case["href"]), case["path"], case["href"])
        for case in got["folder_href"]:
            self.assertEqual(links.folder_href(case["path"]), case["href"])
            self.assertEqual(links.folder_path(case["href"]), case["path"].strip("/").split("/"))

    def test_versions(self):
        for case in self.vectors["versions"]:
            self.assertEqual(protocol.refusal(case["mine"], case["theirs"], "a", "b") is None, case["work_together"],
                             case)


if __name__ == "__main__":
    unittest.main()
