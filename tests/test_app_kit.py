"""What an app is to Lighthouse, besides lighthouse_app's own tests: its manifest as lighthouse_app reads it; its links and its
context events; the panel kit the platform serves (frontend/packages/kit's build)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_interface import events, links, manifest  # noqa: E402
from lighthouse_interface.manifest import ManifestError  # noqa: E402
from lighthouse_interface.manifest import EventDef, PropertyDef  # noqa: E402

FULL = """
name = "notes"
label = "Notes"
version = "1.2.0"
description = "A note pad agents and the user share."
instances = "per-folder"
instructions_file = "instructions.md"

[backend]
python = "notes_app:NotesApp"

[panel]
entry = "panel/index.html"

[[tools]]
name = "add"
description = "Add a note."
input_schema = { type = "object", properties = { text = { type = "string" } }, required = ["text"] }

[[tools]]
name = "pick"
description = "The note the user has picked in the panel."
handled_by = "panel"

[[events]]
name = "notes.added"
properties = ["by", { name = "note", required = true, identifies = true }]
description = "A note was added."

[[pollers]]
name = "inbox"
file = "pollers.py"
class = "InboxPoller"
args = { root = "{cwd}" }

[[handles]]
intent = "open-file"
types = ["text/markdown", "text/*"]

[[links]]
form = "note/<id>"
about = "A note: its id from notes_add. Add #<line> for one line of it."

[[links]]
form = "file/<path...>"

[capabilities]
reads = ["tool_call"]
files = true
"""


def app_folder(toml: str = FULL, files=("panel/index.html", "instructions.md", "pollers.py")) -> str:
    folder = tempfile.mkdtemp()
    for rel in files:
        os.makedirs(os.path.dirname(os.path.join(folder, rel)) or folder, exist_ok=True)
        with open(os.path.join(folder, rel), "w") as fh:
            fh.write("Use notes_add to keep a note.\n" if rel == "instructions.md" else "")
    with open(os.path.join(folder, "app.toml"), "w") as fh:
        fh.write(toml)
    return folder


def without(toml: str, block: str) -> str:
    assert block in toml, block
    return toml.replace(block, "")


class PanelKitTest(unittest.TestCase):
    """The panels' kit (js/kit.js, at /_lighthouse/kit.js), its `el` what each panel builds with; the panel kit
    (/_lighthouse/lighthouse.js) -- each as its build makes it, where the platform serves it from (build.mjs's `places`:
    the panel kit's build)."""
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    KIT = os.path.join(ROOT, "lighthouse", "platform", "panel_kit")

    def test_el_sets_what_it_is_given_and_leaves_out_what_is_not(self):
        if not shutil.which("node"):
            self.skipTest("no node here")
        script = textwrap.dedent("""
            class Node { constructor() { this.attrs = {}; this.kids = []; } setAttribute(k, v) { this.attrs[k] = String(v); }
              addEventListener(k) { this.attrs["on:" + k] = true; } append(k) { this.kids.push(k instanceof Node ? "<node>" : k); } }
            class Input extends Node { constructor() { super(); this.value = ""; } }
            const document = { createElement: (t) => (t === "input" ? new Input() : new Node()) };
            const window = {};
            %s
            const { el } = window.agKit;
            const a = el("button", { class: "b", hidden: false, disabled: true, title: null, "aria-pressed": "false",
                                     onclick: () => {}, text: "Go" }, "x", null, false, [el("i"), ["y"]]);
            const i = el("input", { value: "v", checked: true });
            const j = el("input", { checked: "" }), k = el("input", { checked: 0 });
            console.log(JSON.stringify({ a: [a.className, a.textContent, a.attrs, a.kids],
                                         i: [i.value, i.checked, i.attrs], j: [j.checked, k.checked] }));
        """)
        with open(os.path.join(self.KIT, "kit.js"), encoding="utf-8") as fh:              # (as it is served)
            script %= fh.read()
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got["a"], ["b", "Go", {"disabled": "", "aria-pressed": "false", "on:click": True},
                                    ["x", "<node>", "y"]])
        self.assertEqual(got["i"], ["v", True, {}])
        self.assertEqual(got["j"], [True, False])            # "" as a present attribute (`cond ? "" : null`)

    def test_a_call_the_page_never_answers_fails_after_its_wait(self):
        # the panel kit in a frame whose page posts nothing back (reloaded, gone), its own connection refused: each call
        # of the page's (its hello, a `ui` call) rejected once its wait is over, and an answer coming after it is
        # ignored; a call for both sides waits on no page (over the panel's connection, it fails as that closes). Its
        # connection, opened as its hello is said, is closed once the hello fails: not tried again (a later connect's own)
        if not shutil.which("node"):
            self.skipTest("no node here")
        script = textwrap.dedent("""
            const timers = [], posted = [], on = {};
            globalThis.setTimeout = (fn, ms) => { timers.push({ fn, ms, live: true }); return timers.length - 1; };
            globalThis.clearTimeout = (i) => { if (timers[i]) timers[i].live = false; };
            globalThis.location = { search: "?host=http%%3A%%2F%%2Fdash", origin: "http://own" };
            globalThis.console.warn = () => {};
            globalThis.WebSocket = class { constructor() { queueMicrotask(() => this.onclose()); } };   // refused
            globalThis.document = { documentElement: { style: { setProperty() {} }, dataset: {} } };
            globalThis.requestAnimationFrame = () => 0;
            const parent = { postMessage: (m) => posted.push(m) };
            globalThis.window = { parent, addEventListener: (k, fn) => { on[k] = fn; } };
            %s
            const fire = (i) => { const t = timers[i]; if (t.live) { t.live = false; t.fn(); } };
            const reply = (m) => on.message({ source: parent, origin: "http://dash", data: { ag: 1, ...m } });
            const hello = { protocol: "1.0", instance: { app: "a", group: "g", id: "i" } };
            const waits = (ms) => timers.filter((t) => t.ms === ms);        // the page's calls' (30 s), the connection's tries
            (async () => {
              const first = window.Lighthouse.connect().then(() => "ok", (e) => e.message);
              fire(0);
              reply({ re: posted[0].id, ok: true, value: hello });   // too late: ignored
              const out = { hello: await first, waits: [timers[0].ms] };
              out.tried = waits(1000).map((t) => t.live);                // its connection's next try: none
              const again = window.Lighthouse.connect();                  // answered in time: its timer cleared
              reply({ re: posted[1].id, ok: true, value: hello });
              await again;
              out.cleared = !waits(30000)[1].live;
              const lighthouse = await again;
              const n = timers.length;
              const focus = lighthouse.ui.focus("c1").then(() => "ok", (e) => e.message);   // the page's
              const read = lighthouse.events.read(["x"]).then(() => "ok", (e) => e.message);  // the connection's: closed
              out.waits.push(timers[n].ms);
              out.timers = timers.length - n;
              fire(n);
              out.focus = await focus; out.read = await read;
              console.log(JSON.stringify(out));
            })();
        """)
        with open(os.path.join(self.KIT, "lighthouse.js"), encoding="utf-8") as fh:          # (as it is served: built)
            script %= fh.read()
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got["hello"], "_hello: the platform did not answer in 30 s")
        self.assertTrue(got["cleared"])
        self.assertEqual(got["tried"], [False])
        self.assertEqual((got["waits"], got["timers"]), ([30000, 30000], 1))   # (none for the connection's call)
        self.assertEqual(got["focus"], "ui.focus: the platform did not answer in 30 s")
        self.assertEqual(got["read"], "events.read: the panel's connection is closed")


class ManifestTest(unittest.TestCase):
    def test_a_full_manifest_reads_as_written(self):
        folder = app_folder()
        m = manifest.load(folder)
        self.assertEqual((m.name, m.label, m.version, m.instances), ("notes", "Notes", "1.2.0", "per-folder"))
        self.assertEqual(m.instructions, "Use notes_add to keep a note.\n")
        self.assertEqual(m.backend.python, "notes_app:NotesApp")
        self.assertEqual(m.panel_path(), os.path.join(os.path.abspath(folder), "panel/index.html"))
        self.assertEqual([t.name for t in m.tools], ["add", "pick"])
        self.assertEqual(m.tool("pick").handled_by, "panel")
        self.assertEqual(m.tool("pick").input_schema, {"type": "object", "properties": {}})
        self.assertEqual(m.events[0], EventDef("notes.added", (PropertyDef("by"),               # plain data, lighthouse_app's
                                                                PropertyDef("note", required=True, identifies=True))))
        self.assertEqual(m.pollers[0].catalog(m.folder),
                         {"class": "InboxPoller", "args": {"root": "{cwd}"},
                          "file": os.path.join(m.folder, "pollers.py")})
        self.assertEqual(m.capabilities.reads, ("tool_call",))
        self.assertTrue(m.capabilities.files)
        self.assertEqual(len(m.capabilities.asked()), 2)
        json.dumps(m.to_dict())                                   # all of it is JSON

    def test_a_tool_as_agents_see_it_carries_the_app_s_name(self):
        m = manifest.load(app_folder())
        self.assertEqual(m.tool("add").mcp("notes")["name"], "notes_add")
        self.assertEqual(m.tool("add").mcp("notes")["inputSchema"]["required"], ["text"])
        self.assertIn("instance", m.tool("add").mcp("notes")["inputSchema"]["properties"])     # the host's
        self.assertEqual(m.tool("add").mcp("notes", "Notes")["description"], "Notes: Add a note.")
        self.assertNotIn("instance", m.tool("add").input_schema["properties"])                  # not the manifest's
        self.assertEqual(manifest.split_tool_name("notes_add", ["notes", "browser"]), ("notes", "add"))
        self.assertEqual(manifest.split_tool_name("my_app_go", ["my", "my_app"]), ("my_app", "go"))
        self.assertIsNone(manifest.split_tool_name("other_go", ["notes"]))
        self.assertIsNone(manifest.split_tool_name("notes_", ["notes"]))

    def test_what_it_may_insert_and_read(self):
        m = manifest.load(app_folder())
        self.assertTrue(m.may_insert("notes.added"))
        self.assertTrue(m.may_insert("context_stream"))
        self.assertFalse(m.may_insert("notes.removed"))           # not declared
        self.assertFalse(m.may_insert("user_message"))
        self.assertFalse(m.may_insert("app_attached"))            # the host's own
        self.assertTrue(m.may_read("notes.anything"))
        self.assertTrue(m.may_read("app_attached"))
        self.assertTrue(m.may_read("tool_call"))                  # asked for
        self.assertFalse(m.may_read("user_message"))

    def test_an_intent_by_media_type(self):
        h = manifest.load(app_folder()).handles[0]
        self.assertTrue(h.takes("open-file", "text/markdown"))
        self.assertTrue(h.takes("open-file", "text/x-python"))
        self.assertFalse(h.takes("open-file", "application/pdf"))
        self.assertFalse(h.takes("open-url"))
        self.assertTrue(manifest.Handles("open-file").takes("open-file", "application/pdf"))

    def test_a_panel_only_app_with_no_backend(self):
        toml = without(FULL, '[backend]\npython = "notes_app:NotesApp"\n')
        toml = toml.replace('description = "Add a note."', 'description = "Add a note."\nhandled_by = "panel"')
        m = manifest.parse(__import__("tomllib").loads(toml))       # no folder: its files are not looked for
        self.assertIsNone(m.backend.python)
        self.assertEqual({t.handled_by for t in m.tools}, {"panel"})

    def refused(self, toml: str, says: str, files=("panel/index.html", "instructions.md", "pollers.py")):
        with self.assertRaises(ManifestError) as ctx:
            manifest.load(app_folder(toml, files))
        self.assertIn(says, str(ctx.exception))
        self.assertIn("app.toml", str(ctx.exception))

    def test_what_a_manifest_may_not_say(self):
        self.refused(FULL.replace('name = "notes"', 'name = "Notes"'), "name: 'Notes'")
        self.refused(FULL.replace('name = "notes"', 'name = "x"\nhomepage = "y"'), "homepage: not a key here")
        self.refused(FULL.replace('instances = "per-folder"', 'instances = "two"'), "instances: 'two'")
        self.refused(FULL.replace('name = "notes.added"', 'name = "added"'), "events[0].name")
        self.refused(FULL.replace('properties = ["by",', 'properties = ["channel",'), "is the host's")
        self.refused(FULL.replace('properties = ["by",', 'properties = ["9by",'), "properties[0].name")
        self.refused(FULL.replace('required = true', 'required = "yes"'), "properties[1].required")
        self.refused(FULL.replace('properties = ["by",', 'properties = ["note",'), "a property named twice")
        self.refused(FULL.replace('name = "pick"', 'name = "add"'), "'add' twice")
        self.refused(FULL.replace('name = "pick"', 'name = "' + "p" * 60 + '"'), "longer than 64")
        self.refused(FULL.replace('intent = "open-file"', 'intent = "open-door"'), "'open-door'")
        self.refused(FULL.replace('intent = "open-file"', 'intent = "open-url"'), "for open-file only")
        self.refused(FULL.replace("files = true", "network = true"), "capabilities.network: not a key here")
        self.refused(FULL.replace('python = "notes_app:NotesApp"', 'python = "notes_app"'), "\"module:Class\"")
        self.refused(FULL.replace('python = "notes_app:NotesApp"', 'python = "a:B"\ncommand = ["x"]'), "not both")
        self.refused(FULL.replace('instructions_file = "instructions.md"',
                                  'instructions = "hi"\ninstructions_file = "instructions.md"'), "not both")
        self.refused(FULL.replace('input_schema = { type = "object",', 'input_schema = { type = "array",'),
                     "input_schema")
        self.refused(FULL.replace('text = { type = "string" }', 'instance = { type = "string" }'), "the host's argument")
        self.refused(FULL, "panel.entry: panel/index.html: no such file", files=("instructions.md", "pollers.py"))
        self.refused(FULL, "pollers[0].file: pollers.py: no such file", files=("panel/index.html", "instructions.md"))
        self.refused(FULL.replace('entry = "panel/index.html"', 'entry = "../elsewhere.html"'),
                     "is outside the app's folder")
        self.refused(FULL.replace('entry = "panel/index.html"', 'entry = "/etc/hosts"'), "not an absolute one")
        self.refused(FULL.replace("[[pollers]]", "[[pollers]]").replace('class = "InboxPoller"', 'class = "a.B"'),
                     "pollers[0].class")
        self.refused("name = 3", "name: a string, not int")
        self.refused("name = \"x\"\nname2 = ", "app.toml:")             # not TOML

    def test_what_adding_it_to_an_actor_or_a_task_does(self):
        """`on_task`: a task app joins the task unless it says otherwise; a group app, in no task, is not added unless it
        says "folder" -- and can't say "join"."""
        parse = manifest.parse
        self.assertEqual(parse({"name": "x"}).on_task, "join")
        self.assertEqual(parse({"name": "x", "access": "group"}).on_task, "no")
        self.assertEqual(parse({"name": "x", "access": "group", "on_task": "folder"}).on_task, "folder")
        self.assertEqual(parse({"name": "x", "on_task": "no"}).to_dict()["on_task"], "no")      # as the page reads it
        self.refused(FULL.replace('instances = "per-folder"', 'instances = "per-folder"\non_task = "beside"'),
                     "on_task: 'beside'")
        self.refused(FULL.replace('instances = "per-folder"', 'instances = "per-folder"\naccess = "group"\n'
                                  'on_task = "join"'), "is in no task")

    def test_a_tool_the_backend_handles_needs_a_backend_and_a_panel_tool_a_panel(self):
        self.refused(without(FULL, '[backend]\npython = "notes_app:NotesApp"\n'), "tools[0].handled_by")
        no_panel = without(FULL, '[panel]\nentry = "panel/index.html"\n')
        self.refused(no_panel, "tools[1].handled_by")
        self.refused(no_panel.replace('handled_by = "panel"\n', ""), "handles: an app handles intents in its panel")

    def test_its_panel_s_small_form_and_popups(self):
        """(1.3) `[panel] compact`: a small form of its own, minimized (else the page's bar); `popups`: names, each its
        entry's own page in a frame of its own -- both as the page reads them."""
        parse = manifest.parse
        plain = parse({"name": "x", "panel": {"entry": "i.html"}})
        self.assertEqual((plain.compact, plain.popups), (False, ()))
        self.assertEqual({k: plain.to_dict()[k] for k in ("panel", "compact", "popups")},
                         {"panel": "i.html", "compact": False, "popups": []})
        m = parse({"name": "x", "panel": {"entry": "i.html", "compact": True, "popups": ["notes", "peek_2"]}})
        self.assertEqual((m.compact, m.popups), (True, ("notes", "peek_2")))
        self.assertEqual(m.to_dict()["popups"], ["notes", "peek_2"])
        self.assertEqual(parse({"name": "x"}).to_dict()["compact"], False)          # no panel: none
        on = FULL.replace('entry = "panel/index.html"', 'entry = "panel/index.html"\ncompact = true\npopups = ["card"]')
        self.assertEqual(manifest.load(app_folder(on)).popups, ("card",))
        self.refused(on.replace("compact = true", 'compact = "yes"'), "panel.compact: true or false")
        self.refused(on.replace('popups = ["card"]', 'popups = "card"'), "panel.popups: a list of strings")
        self.refused(on.replace('popups = ["card"]', 'popups = ["Card"]'), "panel.popups[0]: 'Card'")
        self.refused(on.replace('popups = ["card"]', 'popups = ["card", "card"]'), "a popup named twice")
        self.refused(on.replace("compact = true", "small = true"), "panel.small: not a key here")

    def test_no_such_folder(self):
        with self.assertRaises(ManifestError):
            manifest.load(os.path.join(tempfile.mkdtemp(), "nothing"))


class LinksTest(unittest.TestCase):
    """Links to things in apps, `ag://<app>/<path>`: an app's [[links]] forms, read, matched and told to agents."""

    def test_its_forms_match_paths_and_hand_back_their_values_decoded(self):
        m = manifest.load(app_folder())
        self.assertEqual([k.form for k in m.links], ["note/<id>", "file/<path...>"])
        self.assertEqual(m.link("note/a1b2")[1], {"id": "a1b2"})
        self.assertEqual(m.link("note/a%20b")[1], {"id": "a b"})
        self.assertIsNone(m.link("note/a1/b2"))                    # <id> is one segment
        self.assertIsNone(m.link("note/"))
        self.assertIsNone(m.link("notes/a1"))
        self.assertEqual(m.link("file//Users/x/a%20b.py")[1], {"path": "/Users/x/a b.py"})   # <path...>: the rest
        self.assertEqual(m.link("file/src/a.py")[0].form, "file/<path...>")
        self.assertEqual(m.to_dict()["links"][0], {"form": "note/<id>",
                                                   "about": "A note: its id from notes_add. Add #<line> for one line of it."})

    def test_a_link_read_and_written(self):
        h = links.parse("ag://notes/note/a1b2?instance=i9#l%203")
        self.assertEqual((h.app, h.path, h.part, h.instance), ("notes", "note/a1b2", "l 3", "i9"))
        self.assertEqual(links.parse("ag://notes").path, "")
        for no in ("https://x.org/a", "ag:notes/x", "ag://Notes/x", "ag://9x/y", "page:abc123", "", None):
            self.assertIsNone(links.parse(no), no)
        made = links.href("notes", "file//Users/x/a b.py", part="L12", instance="i9")
        self.assertEqual(made, "ag://notes/file//Users/x/a%20b.py?instance=i9#L12")
        back = links.parse(made)
        self.assertEqual(manifest.load(app_folder()).link(back.path)[1], {"path": "/Users/x/a b.py"})

    def test_agents_are_told_each_form_after_the_app_s_instructions(self):
        m = manifest.load(app_folder())
        told = m.told()
        self.assertTrue(told.startswith("Use notes_add to keep a note."))
        self.assertIn("`[its name](ag://notes/note/<id>?instance=<its id>)`, in one of these forms", told)
        self.assertIn("- `ag://notes/note/<id>`: A note: its id from notes_add.", told)
        self.assertIn("- `ag://notes/file/<path...>`", told)
        self.assertIn("Each link names its Notes: `?instance=<its id>` before any #", told)
        self.assertIn("For one on a machine instead, `?new=1&machine=<machine>`", told)   # per-folder: one there
        self.assertTrue(told.endswith("A link that names neither opens nothing."))
        one = manifest.parse({"name": "x", "instances": "one", "panel": {"entry": "i.html"},
                             "links": [{"form": "a/<b>"}]})
        self.assertIn("`?instance=<its id>`", one.told())         # every link names its instance, even of one
        self.assertNotIn("?new=1", one.told())                     # one a group: never a new one
        self.assertEqual(manifest.parse({"name": "x"}).told(), "")

    def test_a_form_it_may_not_have(self):
        refused = ManifestTest.refused
        for form, says in (("", "none empty"), ("/note/<id>", "none empty"), ("note/<id>/", "none empty"),
                           ("note//<id>", "none empty"), ("note/<id>/<id>", "<id> twice"),
                           ("<rest...>/x", "comes last"), ("note/<Id>", "neither a word"), ("a b", "neither a word")):
            refused(self, FULL.replace('form = "note/<id>"', f"form = {json.dumps(form)}"), f"links[0].form: ")
            with self.assertRaises(ValueError) as ctx:
                links.form(form)
            self.assertIn(says, str(ctx.exception))
        refused(self, FULL.replace('form = "file/<path...>"', 'form = "note/<id>"'), "links: a form given twice")
        refused(self, FULL.replace('form = "note/<id>"', 'form = "note/<id>"\nopens = "x"'), "links[0].opens: not a key")
        refused(self, without(FULL, '[panel]\nentry = "panel/index.html"\n').replace('handled_by = "panel"\n', "")
                .replace('[[handles]]\nintent = "open-file"\ntypes = ["text/markdown", "text/*"]\n', ""),
                "links: an app opens links in its panel")


class EventsTest(unittest.TestCase):
    """What an app inserts for agents, in the shapes ag's policies read (proactive_context_manager/events.py)."""

    def test_a_context_stream_and_an_environment_update_as_ag_makes_them(self):
        c = events.context_stream("Notes", "the user", "pinned it", timestamp=5.0, id="p1")
        self.assertEqual(c, {"type": "context_stream", "id": "p1", "text": "the user in Notes: pinned it",
                             "payload": {"stream": "Notes", "author": "the user", "text": "pinned it", "timestamp": 5.0}})
        u = events.environment_update("/w/a.md", "saved by the user", source="notes")
        self.assertEqual((u["text"], u["payload"]["source"]), ("/w/a.md: saved by the user", "notes"))
        self.assertIsInstance(u["payload"]["timestamp"], float)               # now, where none was given

    def test_what_is_not_in_the_shape(self):
        for bad in ({"type": "notes.x", "payload": {}}, {"type": "context_stream", "payload": "x"},
                    {"type": "context_stream", "payload": {"stream": "", "author": "a", "text": "t"}},
                    {"type": "environment_update", "payload": {"subject": "s", "what": 3}}):
            with self.assertRaises(ValueError):
                events.checked(bad)


if __name__ == "__main__":
    unittest.main()
