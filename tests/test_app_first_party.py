"""First party apps and the capabilities only they may ask, the system tier's: `chat`, an agent's pane. An app is first
party when Lighthouse ships it -- read from its folder in the repository's apps/ -- decided by one function
(lighthouse_interface's capabilities.first_party); a test makes one first party by LIGHTHOUSE_FIRST_PARTY_APPS, never by
shipping one. The capability rules refuse its `chat` calls to any app that is not first party, and to one that does not
ask it. (The installer's refusal and the platform's own check are the TypeScript platform's: its installer and dispatch
tests, and test_app_installer's.)"""
import os
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse_interface import capabilities as rules  # noqa: E402
from lighthouse_interface import definition  # noqa: E402
from lighthouse_interface.errors import Refused  # noqa: E402
from lighthouse_interface.manifest import CAPABILITIES, load, parse  # noqa: E402

TOML = """
name = "pane"
label = "Pane"
version = "1"
lighthouse = "1.3"
[panel]
entry = "index.html"
[capabilities]
chat = true
"""


def app_in(root: str, toml: str = TOML, name: str = "pane") -> str:
    folder = os.path.join(root, name)
    os.makedirs(folder)
    with open(os.path.join(folder, "app.toml"), "w") as fh:
        fh.write(toml)
    with open(os.path.join(folder, "index.html"), "w") as fh:
        fh.write("<!doctype html><title>pane</title>")
    return folder


#: A system call of `chat`'s, for this test (definition.SYSTEM has the pane's).
PROBE = definition.Call("agents.probe", definition.BOTH, {"channel": "string"}, "object", "chat")


class FirstPartyTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def test_the_capability_an_app_asks_and_the_user_is_shown(self):
        m = parse({"name": "pane", "label": "Pane", "capabilities": {"chat": True}})
        self.assertTrue(m.capabilities.chat)
        self.assertTrue(m.to_dict()["capabilities"]["chat"])
        self.assertIn(CAPABILITIES["chat"], m.capabilities.asked())
        self.assertIn("only an app that comes with Lighthouse", CAPABILITIES["chat"])
        self.assertFalse(parse({"name": "plain"}).capabilities.chat)
        self.assertEqual(rules.FIRST_PARTY_ONLY, definition.SYSTEM_CAPABILITIES)      # chat, and the shell's after it
        self.assertEqual(rules.FIRST_PARTY_ONLY[0], "chat")

    def test_an_app_shipped_with_lighthouse_is_first_party_and_no_other(self):
        shipped = os.path.join(self.root, "apps")
        m = load(app_in(shipped))
        self.assertTrue(rules.first_party(m, (shipped,)))
        self.assertFalse(rules.first_party(m))                              # not shipped: no folder named
        self.assertFalse(rules.first_party(m, (self.root,)))               # its folder directly in it, not deeper
        self.assertFalse(rules.first_party(parse({"name": "pane"}), (shipped,)))   # read from no folder
        linked = os.path.join(self.root, "elsewhere")
        os.makedirs(linked)
        os.symlink(os.path.join(shipped, "pane"), os.path.join(linked, "pane"))
        self.assertTrue(rules.first_party(load(os.path.join(linked, "pane")), (shipped,)))   # its real folder's
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(os.path.isfile(os.path.join(root, "apps", "README.md")))        # the repository's, at its top

    def test_a_test_makes_one_first_party_by_its_folder_in_the_environment(self):
        tests = os.path.join(self.root, "first-party")
        m = load(app_in(tests))
        self.assertFalse(rules.first_party(m))
        with mock.patch.dict(os.environ, {rules.FIRST_PARTY_ENV: os.pathsep.join(["/nowhere", tests])}):
            self.assertTrue(rules.first_party(m))
        self.assertIsNone(rules.first_party_refusal(parse({"name": "plain"})))
        said = rules.first_party_refusal(m)
        self.assertIn("capabilities.chat", said)
        self.assertIn("only an app that comes with Lighthouse", said)

    def test_each_chat_call_needs_the_capability_and_first_party(self):
        shipped = os.path.join(self.root, "shipped")
        first = load(app_in(shipped))
        asks_not = load(app_in(shipped, TOML.replace("chat = true", "notify = true"), "other"))
        elsewhere = load(app_in(os.path.join(self.root, "path")))
        args = {"channel": "c9"}
        with mock.patch.dict(definition.SYSTEM, {PROBE.name: PROBE}):
            for way in (definition.BACKEND, definition.PANEL):
                rules.check(first, PROBE.name, args, (), way, first_party=True)
                with self.assertRaisesRegex(Refused, "only an app that comes with Lighthouse"):
                    rules.check(elsewhere, PROBE.name, args, (), way, first_party=False)
                with self.assertRaisesRegex(Refused, r"capabilities\.chat"):
                    rules.check(asks_not, PROBE.name, args, (), way, first_party=True)


#: The repository's apps/, where the first party apps are (the installer's finding.SHIPPED).
APPS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "apps")
#: A value of each type a call takes, for arguments that pass its check (capabilities.arguments).
SAMPLE = {"string": "x", "array": ["c1"], "object": {}, "boolean": False, "integer": 0, "number": 0}


def shipped(name: str):
    """First party app `name`'s manifest, as its app.toml says it (read from no folder: its built panel not needed)."""
    with open(os.path.join(APPS, name, "app.toml"), "rb") as fh:
        return parse(tomllib.load(fh))


def given(call: "definition.Call") -> dict:
    """`call`'s required arguments, each a value of its type."""
    return {p: SAMPLE[t] for p, t in call.params.items() if not p.endswith("?")}


class ChatRegroupsAloneTest(unittest.TestCase):
    """(Step 35) Chat's Details moves its agent to another group (tree.regroup) with the system capability `regroup`,
    which allows that call alone -- not `organize`, every other change of the list, agents started and apps opened:
    Chat draws what agents write (html blocks, links, apps' messages), so it is given nothing more."""

    def setUp(self):
        self.chat = shipped("chat")

    def test_chat_asks_regroup_and_not_organize(self):
        self.assertTrue(self.chat.capabilities.regroup)
        self.assertFalse(self.chat.capabilities.organize)
        self.assertEqual(definition.SYSTEM["tree.regroup"].capability, "regroup")
        self.assertEqual([n for n, c in definition.SYSTEM.items() if c.capability == "regroup"], ["tree.regroup"])

    def test_chat_may_regroup_and_may_make_no_other_tree_call(self):
        tree = [n for n in definition.SYSTEM if n.startswith("tree.")]
        self.assertIn("tree.move", tree)
        for way in (definition.PANEL, definition.BACKEND):
            for name in tree:
                with self.subTest(call=name, side=way):
                    args = given(definition.SYSTEM[name])
                    if name == "tree.regroup":
                        rules.check(self.chat, name, {**args, "items": ["c1", "app:n1"]}, (), way, first_party=True)
                        rules.check(self.chat, name, {**args, "items": ["c1"], "plan": True}, (), way,
                                    first_party=True)
                        continue
                    # (each refused for its own capability: organize's, or -- tree.ls, 1.14 -- coordinate's)
                    needs = definition.SYSTEM[name].capability
                    self.assertIn(needs, ("organize", "coordinate"), name)
                    with self.assertRaisesRegex(Refused, rf"capabilities\.{needs}"):
                        rules.check(self.chat, name, args, (), way, first_party=True)

    def test_chat_may_make_none_of_organize_s_calls(self):
        calls = [n for n, c in definition.SYSTEM.items() if c.capability == "organize"]
        self.assertTrue({"agents.create", "apps.open", "tree.set_group", "tree.close"} <= set(calls))
        for name in calls:
            with self.subTest(call=name):
                with self.assertRaises(Refused):
                    rules.check(self.chat, name, given(definition.SYSTEM[name]), (), definition.PANEL,
                                first_party=True)

    def test_organize_alone_no_longer_regroups(self):
        organizer = parse({"name": "o", "label": "O", "capabilities": {"organize": True}})
        with self.assertRaisesRegex(Refused, r"capabilities\.regroup"):
            rules.check(organizer, "tree.regroup", {"to": "lab", "items": ["c1"]}, (), definition.PANEL,
                        first_party=True)

    def test_chat_may_not_merge_a_group(self):
        """A group merged whole into another (tree.regroup's `from_group`, its plan too) needs `organize` besides
        `regroup`: Chat moves its own agent, never a whole group."""
        for way in (definition.PANEL, definition.BACKEND):
            for plan in (False, True):
                with self.subTest(side=way, plan=plan):
                    with self.assertRaisesRegex(Refused, r"from_group.*capabilities\.organize"):
                        rules.check(self.chat, "tree.regroup", {"to": "lab", "from_group": "demo", "plan": plan}, (),
                                    way, first_party=True)

    def test_merging_in_manage_groups_asks_regroup_and_organize(self):
        groups = shipped("groups")
        self.assertTrue(groups.capabilities.regroup)
        self.assertTrue(groups.capabilities.organize)
        rules.check(groups, "tree.regroup", {"to": "lab", "from_group": "demo"}, (), definition.PANEL, first_party=True)
        regroup_alone = parse({"name": "r", "label": "R", "capabilities": {"regroup": True}})
        with self.assertRaisesRegex(Refused, r"capabilities\.organize"):
            rules.check(regroup_alone, "tree.regroup", {"to": "lab", "from_group": "demo"}, (), definition.PANEL,
                        first_party=True)


if __name__ == "__main__":
    unittest.main()
