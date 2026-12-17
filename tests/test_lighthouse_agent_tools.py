"""The lighthouse app (apps/lighthouse, DESIGN.md step 37.2): Lighthouse's own tools for agents, each answered from what the
platform says of the agent whose call it is (the system capability `coordinate`, asked by the call's id) -- here on a
fake of those answers: the words its tools answer (as the platform's own tools said them before, word for word), the
call made as the agent's own (apps_call), the list (platform_ls) and `lighthouse actors`' list operations, each asked by
the call's id alone; and its manifest: for every agent, its tools by their names as written, one handler each."""
import json
import os
import sys
import unittest
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "apps", "lighthouse"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_app import Invalid  # noqa: E402
from lighthouse_interface import manifest  # noqa: E402

from agent_tools import backend, coordination, tools  # noqa: E402
from agent_tools.keeper import Keeper  # noqa: E402

TOOL = lambda name, as_=None, respond=True: {"name": name, "as": as_ or name, "description": f"{name}.",  # noqa: E731
                                            "input_schema": {"type": "object", "properties": {}}, "respond": respond}
APPS = [
    {"name": "book", "label": "Book", "description": "book's", "access": "task", "agent": {"offered": False},
     "exact_tool_names": False, "told": "Use book.", "tools": [TOOL("add", "book_add")]},
    {"name": "lighthouse", "label": "Lighthouse", "description": "Lighthouse's own", "access": "all",
     "agent": {"offered": False}, "exact_tool_names": True, "told": "", "tools": [TOOL("apps_list")]},
    {"name": "notes", "label": "Notes", "description": "notes's", "access": "group", "agent": {"offered": True},
     "exact_tool_names": False, "told": "Use notes.", "tools": [TOOL("add", "notes_add")]},
]


class Ask:
    """The platform's coordinate calls, faked: each one asked kept, by the call's id it named."""

    def __init__(self, coordinator=False, instances=None):
        self.asked = []
        me = self

        class Part:
            def __init__(self, part):
                self.part = part

            def __getattr__(self, call):
                def made(*args):
                    me.asked.append((f"{self.part}.{call}",) + args)
                    return me.answer(f"{self.part}.{call}", *args)
                return made

        self.agents, self.access, self.apps, self.tools, self.tree, self.actors = (
            Part("agents"), Part("access"), Part("apps"), Part("tools"), Part("tree"), Part("actors"))
        self.coordinator = coordinator
        self.instances = instances if instances is not None else [
            {"id": "b1", "app": "book", "name": "Trip", "folder": "/w", "shown": "Book (id b1)",
             "why": "your task (task:1)", "others": ["c2"]}]

    def answer(self, call, *args):
        if call == "agents.told":
            return {"apps": APPS, "offered": ["lighthouse", "notes"], "coordinator": self.coordinator}
        if call == "access.usable":
            return {"coordinator": self.coordinator, "group_apps": ["Notes"],
                    "instances": [] if self.coordinator else self.instances}
        if call == "apps.open_as":
            return {"id": "b4", "app": args[1], "folder": "/w", "link": f"ag://{args[1]}?instance=b4"}
        if call == "tools.call_as":
            return {"content": [{"type": "text", "text": f"{args[1]} as c1"}], "isError": False}
        if call == "tree.ls":
            return f"c1 at {args[1] or 'here'}"
        if call == "actors.list_op":
            return {"saved": True, "folder": None, "op": args[1]}
        raise AssertionError(call)


CALLER = SimpleNamespace(channel="c1", gatherer="g", call="call-1")


class WordsTest(unittest.TestCase):
    def test_apps_list_and_apps_help_say_what_the_platform_did(self):
        ask = Ask()
        self.assertEqual(tools.apps_list(ask, {}, CALLER),
                         "Apps installed:\n- Book (book): book's. Used by every agent of the group. Tools: book_add.\n"
                         "- Lighthouse (lighthouse): Lighthouse's own. Used by every agent. Tools: apps_list.\n"
                         "- Notes (notes): notes's. Used by every agent of the group. It can start with an agent of its "
                         "own. Tools: notes_add.\n\napps_help <app> gives one's instructions and its tools.")
        help_ = tools.apps_help(ask, {"app": "NOTES"}, CALLER)
        self.assertTrue(help_.startswith("# Notes (notes)\nUsed by every agent of the group.\n\nUse notes.\n\n## Tools\n"
                                         "[\n {\n  \"name\": \"notes_add\""), help_)
        self.assertTrue(help_.endswith("Each also takes `instance`: which one, if you may use more than one.\n\nA tool "
                                       "you were not given by name: apps_call with `app`, `tool` and `arguments`."))
        with self.assertRaises(Invalid) as ctx:
            tools.apps_help(ask, {}, CALLER)
        self.assertEqual(str(ctx.exception), "(none): no such app installed (book, lighthouse, notes)")
        self.assertTrue(all(a[0] == "agents.told" and a[1] == "call-1" for a in ask.asked), ask.asked)

    def test_apps_mine_says_the_instances_and_who_else_is_in_their_task(self):
        self.assertEqual(tools.apps_mine(Ask(), {}, CALLER),
                         "The instances you may use now: every one open in your group. An app with none open, one is "
                         "opened for you on first use.\n- Book (id b1) in /w: your task (task:1) (with agents c2)")
        self.assertEqual(tools.apps_mine(Ask(coordinator=True), {}, CALLER),
                         "The instances you may use now: every one open in your group. An app with none open, one is "
                         "opened for you on first use.\nNone is open for you now.")
        # an instance of an app with a panel: its pane's link, and how to point the user to it
        linked = Ask(instances=[
            {"id": "b1", "app": "book", "name": "Trip", "folder": "/w", "shown": "Book (id b1)",
             "why": "your task (task:1)", "others": [], "link": None},
            {"id": "n1", "app": "notes", "name": "To do", "folder": None, "shown": "Notes 'To do' (id n1)",
             "why": "your group", "others": [], "link": "ag://notes?instance=n1"}])
        self.assertEqual(tools.apps_mine(linked, {}, CALLER),
                         "The instances you may use now: every one open in your group. An app with none open, one is "
                         "opened for you on first use.\n- Book (id b1) in /w: your task (task:1)\n"
                         "- Notes 'To do' (id n1): your group -- link: ag://notes?instance=n1\n"
                         "To point the user to one, link it in your reply: [its name](its link) -- a click shows it.")

    def test_an_app_only_another_lighthouse_hosts_said_where_it_runs_and_those_not_offered(self):
        """(2026-12-15) The platform's told: an app only another Lighthouse instance hosts with its `on`, those it
        cannot offer as `newer`; apps_mine's instance of another's with its `on`. One hosted here: as before."""
        on_a = {"name": "a", "machine": "m1"}
        remote = {"name": "browser", "label": "Browser", "description": "a browser", "access": "task",
                  "agent": {"offered": False}, "exact_tool_names": False, "told": "Use it.",
                  "tools": [TOOL("tabs", "browser_tabs")], "on": [on_a]}
        newer = [{"name": "chart", "label": "Chart", "on": [on_a], "why": "Chart needs Lighthouse's app protocol 1.99."}]
        ask = Ask(instances=[{"id": "r1", "app": "browser", "name": "", "folder": None, "shown": "Browser (id r1)",
                              "why": "your group", "others": [], "on": on_a}])
        ask.answer = lambda call, *args: (
            {"apps": APPS[:1] + [remote], "newer": newer, "offered": [], "coordinator": False}
            if call == "agents.told" else Ask.answer(ask, call, *args))
        self.assertEqual(tools.apps_list(ask, {}, CALLER),
                         "Apps installed:\n- Book (book): book's. Used by every agent of the group. Tools: book_add.\n"
                         "- Browser (browser): a browser. Used by every agent of the group. Installed on a · m1, not "
                         "here: its calls run there. Tools: browser_tabs.\n\napps_help <app> gives one's instructions "
                         "and its tools.\n\nNot offered here:\n- Chart (chart) on a · m1 needs a newer Lighthouse here. "
                         "Chart needs Lighthouse's app protocol 1.99.")
        self.assertTrue(tools.apps_help(ask, {"app": "browser"}, CALLER).startswith(
            "# Browser (browser)\nUsed by every agent of the group. Installed on a · m1, not here: its calls run "
            "there.\n\nUse it.\n\n## Tools\n"))
        self.assertTrue(tools.apps_help(ask, {"app": "book"}, CALLER).startswith(
            "# Book (book)\nUsed by every agent of the group.\n\nUse book.\n\n## Tools\n"))
        self.assertTrue(tools.apps_mine(ask, {}, CALLER).endswith("\n- Browser (id r1) on a · m1: your group"))

    def test_apps_open_returns_an_instance_link_for_the_calling_agent(self):
        ask = Ask()
        got = json.loads(tools.apps_open(ask, {"app": " browser "}, CALLER))
        self.assertEqual(ask.asked, [("apps.open_as", "call-1", "browser")])
        self.assertEqual(got, {"id": "b4", "app": "browser", "folder": "/w", "link": "ag://browser?instance=b4"})

    def test_apps_call_calls_the_tool_as_the_agents_own_by_its_name_as_agents_see_it(self):
        ask = Ask()
        got = tools.apps_call(ask, {"app": " book ", "tool": "add", "text": "a", "arguments": {"n": 1},
                                    "instance": "b1"}, CALLER)
        self.assertEqual(ask.asked[-1], ("tools.call_as", "call-1", "book_add", {"text": "a", "n": 1, "instance": "b1"}))
        self.assertEqual((got.content, got.is_error), ([{"type": "text", "text": "book_add as c1"}], False))
        tools.apps_call(ask, {"app": "lighthouse", "tool": "apps_list"}, CALLER)       # (named as written: as it is)
        self.assertEqual(ask.asked[-1], ("tools.call_as", "call-1", "apps_list", {}))
        tools.apps_call(ask, {"app": "book", "tool": "book_add"}, CALLER)            # (already its whole name)
        self.assertEqual(ask.asked[-1][2], "book_add")
        with self.assertRaises(Invalid) as ctx:
            tools.apps_call(ask, {"app": "book"}, CALLER)
        self.assertEqual(str(ctx.exception), "apps_call: `app` and `tool` (apps_help lists an app's tools)")

    def test_platform_ls_and_the_list_operations_ask_by_the_calls_id_alone(self):
        ask = Ask()
        self.assertEqual(tools.platform_ls(ask, {"path": "Work"}, CALLER), "c1 at Work")
        said = tools.HANDLERS["agents_save"](ask, {"ref": "c2", "folder": None, "unfiled": True, "nope": 1}, CALLER)
        self.assertEqual(ask.asked[-1], ("actors.list_op", "call-1", "save", {"ref": "c2", "unfiled": True}))
        self.assertEqual(json.loads(said), {"saved": True, "folder": None, "op": "save"})
        tools.HANDLERS["agents_move"](ask, {"refs": ["c2"], "folder": "top"}, CALLER)
        self.assertEqual(ask.asked[-1], ("actors.list_op", "call-1", "move", {"folder": "top", "refs": ["c2"]}))
        self.assertTrue(all("c1" not in a[1:2] for a in ask.asked), "never the agent's channel: its call's id")


class ManifestTest(unittest.TestCase):
    def test_for_every_agent_its_tools_by_their_names_one_handler_each(self):
        m = manifest.load(os.path.join(HERE, "..", "apps", "lighthouse"))
        self.assertEqual((m.access, m.exact_tool_names, m.capabilities.coordinate), ("all", True, True))
        every = {**tools.HANDLERS, **coordination.handlers(Keeper(None, lambda events: None))}   # (37.3b: theirs too)
        self.assertEqual(sorted(t.name for t in m.tools), sorted(every))
        self.assertEqual(m.agent_tool_name(m.tool("apps_list")), "apps_list")
        self.assertIn("instance", m.tool("apps_call").input_schema["properties"])   # (apps_call's own)
        self.assertEqual([t.name for t in m.tools if t.waits], ["agents_wait"])       # (1.15: bounded, given its time)
        registered = []
        backend.setup(SimpleNamespace(tools=SimpleNamespace(handle=lambda name, fn: registered.append(name))),
                      Keeper(None, lambda events: None))
        self.assertEqual(sorted(registered), sorted(every))


if __name__ == "__main__":
    unittest.main()
