"""Versions of Lighthouse's app protocol: within a major only additions -- the definition's schema checked against the
recorded copy of each 1.x (tests/lighthouse_schema/), so a change that removes or alters a call or handler fails here and
one that adds passes; an app's manifest saying which version it needs (`lighthouse`), refused at install and found broken
-- by a platform, through its routes -- when this Lighthouse speaks an older minor or another major."""

import copy
import dataclasses
import glob
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse.testing import HomeBase, Platform  # noqa: E402
from lighthouse_interface import definition  # noqa: E402
from lighthouse_interface.manifest import ManifestError, TooNew, parse, too_new  # noqa: E402

RECORDED = os.path.join(ROOT, "tests", "lighthouse_schema")


def broken(recorded: dict, now: dict) -> list:
    """What `now` removes or alters of `recorded` (each a definition.schema()): [] when it only adds. A parameter added
    must be optional; a doc may change."""
    out = []
    if recorded["protocol"].split(".")[0] != now["protocol"].split(".")[0]:
        return [f"protocol {recorded['protocol']} -> {now['protocol']}: another major"]
    for kind in ("calls", "handlers"):
        for name, was in recorded[kind].items():
            got = now[kind].get(name)
            if got is None:
                out.append(f"{kind}.{name}: removed")
                continue
            for key in was:
                if key in ("doc", "params"):
                    continue
                if got.get(key) != was[key]:
                    out.append(f"{kind}.{name}.{key}: {was[key]!r} -> {got.get(key)!r}")
            wp, gp = was["params"], got["params"]
            for p, t in wp["properties"].items():
                if p not in gp["properties"]:
                    out.append(f"{kind}.{name}({p}): removed")
                elif gp["properties"][p] != t:
                    out.append(f"{kind}.{name}({p}): {t} -> {gp['properties'][p]}")
            if set(gp["required"]) != set(wp["required"]):
                out.append(f"{kind}.{name}: required {sorted(wp['required'])} -> {sorted(gp['required'])}")
            if gp.get("additionalProperties") != wp.get("additionalProperties"):
                out.append(f"{kind}.{name}: additionalProperties changed")
    return out


class SchemaTest(unittest.TestCase):
    def test_this_major_s_recorded_versions_are_each_kept_by_the_definition(self):
        now = json.loads(json.dumps(definition.schema()))
        major = definition.PROTOCOL[0]
        files = sorted(glob.glob(os.path.join(RECORDED, f"{major}.*.json")))
        self.assertIn(os.path.join(RECORDED, "1.0.json"), files)
        for path in files:
            with open(path) as fh:
                recorded = json.load(fh)
            self.assertEqual(broken(recorded, now), [], f"{os.path.basename(path)}: a 1.x change may only add")

    def test_the_current_version_is_recorded(self):
        path = os.path.join(RECORDED, "%d.%d.json" % definition.PROTOCOL)
        self.assertTrue(os.path.exists(path), f"record {path} (definition.schema(), as JSON)")
        with open(path) as fh:
            self.assertEqual(json.load(fh), json.loads(json.dumps(definition.schema())),
                             "this version's record differs from the definition: a change within it is a new minor")

    def test_the_check_finds_what_is_removed_or_altered_and_lets_additions_be(self):
        with open(os.path.join(RECORDED, "1.0.json")) as fh:
            recorded = json.load(fh)
        added = copy.deepcopy(recorded)
        added["calls"]["agents.fly"] = {"where": "both", "params": {"type": "object", "properties": {}, "required": [],
                                                                    "additionalProperties": False}}
        added["calls"]["agents.send"]["params"]["properties"]["urgent"] = {"type": "boolean"}   # optional
        added["calls"]["agents.send"]["doc"] = "said otherwise"
        self.assertEqual(broken(recorded, added), [])
        for change, said in (
                (lambda s: s["calls"].pop("agents.send"), "calls.agents.send: removed"),
                (lambda s: s["handlers"].pop("tool"), "handlers.tool: removed"),
                (lambda s: s["calls"]["agents.send"]["params"]["properties"].pop("text"), "agents.send(text): removed"),
                (lambda s: s["calls"]["agents.send"]["params"]["properties"].__setitem__("text", {"type": "integer"}),
                 "agents.send(text)"),
                (lambda s: s["calls"]["agents.send"]["params"]["required"].append("urgent"), "required"),
                (lambda s: s["calls"]["notices.send"].__setitem__("capability", None), "capability"),
                (lambda s: s["calls"]["events.subscribe"].__setitem__("stream", False), "stream"),
                (lambda s: s.__setitem__("protocol", "2.0"), "another major")):
            now = copy.deepcopy(recorded)
            change(now)
            self.assertTrue(any(said in b for b in broken(recorded, now)), said)


TOML = """
name = "future"
label = "Future"
version = "1"
lighthouse = "%s"
"""


class ManifestVersionTest(unittest.TestCase):
    def test_what_an_app_needs_and_whether_this_lighthouse_runs_it(self):
        speaks = "%d.%d" % definition.PROTOCOL
        self.assertIsNone(too_new(parse({"name": "a", "lighthouse": speaks})))
        self.assertIsNone(too_new(parse({"name": "a"})))                     # names none
        # (one this reader can't read can't be parsed here: 1.11) what another platform makes of a manifest
        needs = lambda lighthouse: dataclasses.replace(parse({"name": "a", "label": "A"}), lighthouse=lighthouse)
        newer = too_new(needs("1.4"), (1, 0))
        self.assertIn("1.4", newer)
        self.assertIn("1.0", newer)
        self.assertIn("update Lighthouse", newer)
        self.assertIsNone(too_new(needs("1.0"), (1, 3)))   # an older minor runs
        other = too_new(needs("2.0"), (1, 0))
        self.assertIn("a different major", other)
        self.assertIn("different major", too_new(needs("0.9"), (1, 0)))
        with self.assertRaises(ManifestError):
            parse({"name": "a", "lighthouse": "one"})

    def test_one_asking_a_newer_protocol_refused_as_that_before_anything_else_of_it_is_read(self):
        """(1.11) A key or a value only a newer protocol knows is not what the user is told: "update Lighthouse" is."""
        major, minor = definition.PROTOCOL
        later = {"name": "a", "label": "A", "lighthouse": "%d.%d" % (major, minor + 1),
                 "messages": [{"kind": "line", "shape": "card", "zzz": 1}], "yyy": True}
        with self.assertRaises(TooNew) as got:
            parse(later)
        self.assertEqual(str(got.exception), too_new(dataclasses.replace(parse({"name": "a", "label": "A"}),
                                                                         lighthouse=later["lighthouse"])))
        self.assertIn("update Lighthouse to run it", str(got.exception))
        self.assertIsInstance(got.exception, ManifestError)                 # (refused as any manifest is)
        with self.assertRaises(TooNew):
            parse({"name": "a", "lighthouse": "%d.0" % (major + 1)})          # another major



class OnAPlatformTest(HomeBase):
    """The manifest's version as a platform takes it: installing (its routes, as the Apps page and `lighthouse apps
    install` install one) and finding the apps it is given."""

    def folder(self, version: str) -> str:
        src = tempfile.mkdtemp(dir=self.tmp.name)
        with open(os.path.join(src, "app.toml"), "w") as fh:
            fh.write(TOML % version)
        return src

    def test_install_refuses_an_app_needing_a_newer_protocol_saying_which(self):
        d = Platform().within(self)
        major, minor = definition.PROTOCOL
        status, said, _ = d.ask("POST", "/api/apps/stage", {"source": self.folder(f"{major}.{minor + 1}")})
        self.assertEqual(status, 400, said)
        self.assertIn(f"{major}.{minor + 1}", said["error"])
        self.assertIn(f"{major}.{minor}", said["error"])
        incoming = os.path.join(self.home, "apps", ".incoming")
        self.assertEqual(os.listdir(incoming) if os.path.isdir(incoming) else [], [])   # none staged
        staged = d.post("/api/apps/stage", {"source": self.folder(f"{major}.{minor}")})
        d.post("/api/apps/install", {"id": staged["id"]})
        with open(os.path.join(self.home, "apps", "future", "app.toml")) as fh:           # installed
            self.assertIn(f'lighthouse = "{major}.{minor}"', fh.read())

    def test_one_found_that_needs_a_newer_protocol_is_broken_saying_why(self):
        d = Platform(apps=[self.folder("%d.%d" % (definition.PROTOCOL[0] + 1, 0))]).within(self)
        listed = d.get("/api/apps")
        self.assertNotIn("future", [a["name"] for a in listed["apps"]])
        (broken_,) = [b for b in listed["broken"] if os.path.basename(b["folder"]) == "future"]
        self.assertIn("different major", broken_["error"])


if __name__ == "__main__":
    unittest.main()
