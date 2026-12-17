// The interface's vectors of the manifest (lighthouse/platform/protocols/vectors/manifest.json, the bar
// any implementation passes), run against the protocol's reader: each app.toml accepted as what it says, its defaults
// applied -- the JSON the host answers, keys in order -- or refused at its key, as the Python reads it. And a manifest
// loaded from its folder (@lighthouse/protocol/node), its files read there, and the manifest's helpers.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { parse as toml } from "smol-toml";
import { firstParty, FIRST_PARTY_ENV, loadManifest } from "../node/index.ts";
import {
  added,
  capabilitiesAsked,
  check,
  checkedOf,
  installRefusal,
  linkOf,
  ManifestError,
  mayRead,
  offers,
  panelPath,
  parseManifest,
  settingValue,
  splitToolName,
  takes,
  toDict,
  told,
  toolMcp,
  tooNew,
  type Manifest,
} from "./index.ts";

const VECTORS = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols/vectors/manifest.json");
interface Case {
  about: string;
  toml: string[];
  accepted?: Record<string, unknown>;
  refused?: string;
  by?: "schema" | "rule";
}
const vectors = JSON.parse(fs.readFileSync(VECTORS, "utf8")) as { cases: Case[] };

/** The manifest an app.toml's text says, its TOML read as loadManifest reads it (integers told from floats). */
const read = (text: string): Manifest =>
  parseManifest(toml(text, { integersAsBigInt: true }), null, { numbers: "bigint" });
/** What reading it throws: its message. */
function refusal(text: string): string {
  try {
    read(text);
  } catch (e) {
    assert.ok(e instanceof ManifestError, String(e));
    return e.message;
  }
  return "";
}

describe("the manifest's vectors", () => {
  it("accepts each as what it says, as the host answers it, or refuses it at its key", () => {
    assert.equal(vectors.cases.length, 152);
    for (const c of vectors.cases) {
      const text = c.toml.join("\n") + "\n";
      for (const numbers of ["bigint", "number"] as const) {
        const data = toml(text, { integersAsBigInt: numbers === "bigint" });
        let m: Manifest | null = null;
        try {
          m = parseManifest(data, null, { numbers });
        } catch (e) {
          assert.ok(e instanceof ManifestError, `${c.about}: ${String(e)}`);
          assert.equal(c.refused, e.message.split(": ")[1], c.about);
          assert.match(e.message, /^app\.toml: /, c.about);
        }
        if (m) assert.equal(JSON.stringify(toDict(m)), JSON.stringify(c.accepted), c.about);
      }
    }
  });
});

describe("what a refusal says", () => {
  it("says it as the Python does: the value as repr writes it, its type by Python's name", () => {
    const b = 'name = "probe"\n[panel]\nentry = "a.html"\n';
    const said = (v: string): string =>
      refusal(`${b}compact = ${v}\n`).replace("app.toml: panel.compact: true or false, not ", "");
    assert.deepEqual(
      ["1", "1.0", "1e16", "1e-5", "-0.0", "nan", '"it\'s"', '"a\'b\\"c"', '[1, "a", true]', "{a = 1}"].map(said),
      ["1", "1.0", "1e+16", "1e-05", "-0.0", "nan", `"it's"`, `'a\\'b"c'`, "[1, 'a', True]", "{'a': 1}"],
    );
    assert.deepEqual(["1979-05-27T00:32:00-07:00", "07:32:00.5", "1979-05-27"].map(said), [
      "datetime.datetime(1979, 5, 27, 0, 32, tzinfo=datetime.timezone(datetime.timedelta(days=-1, seconds=61200)))",
      "datetime.time(7, 32, 0, 500000)",
      "datetime.date(1979, 5, 27)",
    ]);
    assert.equal(refusal("name = 1.0\n"), "app.toml: name: a string, not float");
    assert.equal(
      refusal('name = "Probe"\n'),
      "app.toml: name: 'Probe': lowercase letters, digits and _, starting with a letter, at most 24",
    );
    assert.equal(
      refusal('name = "probe"\n[[menus]]\ncommand = "c"\non = "task"\n'),
      "app.toml: menus[0].command: 'c': one of its [[commands]]",
    );
    assert.equal(
      refusal(
        'name = "probe"\n[backend]\ncommand = ["x"]\n[[commands]]\nname = "c"\ntitle = "C"\n' +
          '[[menus]]\ncommand = "c"\non = "tab"\nwhen = "status == \'idle\'"\n',
      ),
      "app.toml: menus[0].when: status: not a fact of tab (its facts: actors, panels)",
    );
  });

  it("reads a value as Python's `re` does: a name ending in a newline is one", () => {
    assert.equal(read('name = "probe\\n"\n').label, "probe\n");
  });
});

describe("a manifest loaded from its folder", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "lighthouse-manifest-"));
  after(() => fs.rmSync(root, { recursive: true, force: true }));
  /** An app's folder made: its app.toml and its files. */
  function app(name: string, text: string | null, files: Record<string, string> = {}): string {
    const dir = path.join(root, name);
    fs.mkdirSync(dir, { recursive: true });
    if (text !== null) fs.writeFileSync(path.join(dir, "app.toml"), text);
    for (const [p, body] of Object.entries(files)) {
      fs.mkdirSync(path.dirname(path.join(dir, p)), { recursive: true });
      fs.writeFileSync(path.join(dir, p), body);
    }
    return dir;
  }
  const refused = (dir: string): string => {
    try {
      loadManifest(dir);
    } catch (e) {
      assert.ok(e instanceof ManifestError, String(e));
      return e.message.slice(path.join(dir, "app.toml").length + 2);
    }
    return "";
  };

  it("reads the files it names there: its instructions, its built tools, its panel's entry", () => {
    const dir = app(
      "full",
      'name = "full"\nmark = "mark.svg"\ninstructions_file = "docs/i.md"\ntools_file = "build/tools.json"\n' +
        '[backend]\ncommand = ["x"]\n[panel]\nentry = "panel/index.html"\n[[tools]]\nname = "first"\ndescription = "d"\n' +
        '[context_source]\nentry = "src.ctx:Source"\n',
      {
        "mark.svg": "<svg/>",
        "docs/i.md": "One\r\nTwo\rThree\n",
        "build/tools.json": '[{"name": "built", "description": "d", "input_schema": {"type": "object", "maximum": 3}}]',
        "panel/index.html": "<p>",
        "src/ctx/__init__.py": "",
      },
    );
    const m = loadManifest(dir);
    assert.equal(m.folder, dir);
    assert.equal(m.instructions, "One\nTwo\nThree\n");
    assert.deepEqual(
      m.tools.map((t) => t.name),
      ["first", "built"],
    );
    assert.deepEqual(m.tools[1].input_schema, { type: "object", maximum: 3 });
    assert.equal(panelPath(m), path.join(dir, "panel/index.html"));
    assert.equal(toDict(m).mark, true);
  });

  it("refuses what is not there, or not in its folder, saying which", () => {
    assert.equal(refused(app("none", null)), "no such file");
    assert.equal(
      refused(app("noentry", 'name = "a"\n[panel]\nentry = "x.html"\n')),
      "panel.entry: x.html: no such file in the app's folder",
    );
    const out = app("out", 'name = "a"\n[panel]\nentry = "link/x.html"\n');
    app("elsewhere", null, { "x.html": "x" });
    fs.symlinkSync(path.join(root, "elsewhere"), path.join(out, "link"));
    assert.equal(refused(out), "panel.entry: 'link/x.html' is outside the app's folder");
    assert.equal(
      refused(app("up", 'name = "a"\nmark = "../elsewhere/x.html"\n')),
      "mark: '../elsewhere/x.html' is outside the app's folder",
    );
    assert.equal(
      refused(app("abs", 'name = "a"\nmark = "/etc/hosts"\n')),
      "mark: '/etc/hosts': a path in the app's folder, not an absolute one",
    );
    assert.equal(
      refused(app("noi", 'name = "a"\ninstructions_file = "i.md"\n')),
      "instructions_file: i.md: No such file or directory",
    );
    assert.match(
      refused(app("not", 'name = "a"\ntools_file = "t.json"\n')),
      /^tools_file: t\.json: not JSON \(.*tools_file: t\.json: No such file or directory\)$/,
    );
    assert.equal(
      refused(app("float", 'name = "a"\ntools_file = "t.json"\n', { "t.json": '[{"name": 1.0}]' })),
      "tools[0].name: a string, not float",
    );
    assert.equal(
      refused(app("nomod", 'name = "a"\n[context_source]\nentry = "a.b:C"\n')),
      "context_source.entry: a.b:C: no module a.b in the app's folder",
    );
    assert.equal(refused(app("bom", '﻿name = "a"\n')), "Invalid statement (at line 1, column 1)");
    assert.ok(refused(app("bad", "name = \n")));
  });

  it("is first party read from a folder directly in one Lighthouse ships its apps in, or a test names", () => {
    const shipped = path.join(root, "shipped");
    const m = loadManifest(app("shipped/notes", 'name = "notes"\n'));
    assert.equal(firstParty(m, [shipped]), true);
    assert.equal(firstParty(m, [root]), false);
    assert.equal(firstParty({ folder: null }, [shipped]), false);
    const before = process.env[FIRST_PARTY_ENV];
    process.env[FIRST_PARTY_ENV] = `/nowhere${path.delimiter}${shipped}`;
    try {
      assert.equal(firstParty(m), true);
    } finally {
      if (before === undefined) delete process.env[FIRST_PARTY_ENV];
      else process.env[FIRST_PARTY_ENV] = before;
    }
  });
});

describe("the manifest's helpers", () => {
  const full = vectors.cases.find((c) => c.about.startsWith("(1.4) its contributions"))!;
  const m = read(full.toml.join("\n") + "\n");

  it("says what it adds and offers, as the user is told before installing it", () => {
    const said = added(m);
    assert.ok(said.length > 0 && said.every((s) => typeof s === "string"));
    for (const c of m.commands) {
      if (c.palette) assert.equal(offers(m, c.name, "palette"), true);
      for (const x of m.menus.filter((y) => y.command === c.name)) assert.equal(offers(m, c.name, x.on), true);
    }
    assert.equal(offers(m, "no_such_command", "palette"), false);
    const caps = read('name = "p"\n[capabilities]\nnotify = true\nreads = ["tool_call"]\n').capabilities;
    assert.deepEqual(capabilitiesAsked(caps).length, 2);
    assert.match(capabilitiesAsked(caps)[0], /^reading these events of the gatherer: tool_call$/);
  });

  it("names its tools as agents see them, and back", () => {
    assert.deepEqual(splitToolName("notes_add", ["notes", "no"]), ["notes", "add"]);
    assert.deepEqual(splitToolName("a_b_c", ["a", "a_b"]), ["a_b", "c"]);
    assert.equal(splitToolName("notes_", ["notes"]), null);
    const t = {
      name: "add",
      description: "Add.",
      input_schema: { type: "object", properties: { x: {} } },
      handled_by: "backend",
      respond: true,
      reply: "Done.",
    };
    const listed = toolMcp(t, "notes", "Notes");
    assert.equal(listed.name, "notes_add");
    assert.equal(listed.description, "Notes: Add.");
    assert.deepEqual(Object.keys((listed.inputSchema as { properties: object }).properties), ["x", "instance"]);
    // (1.13) a tool with no response: no instance answers it, so none is asked
    const quiet = toolMcp({ ...t, respond: false }, "notes", "Notes");
    assert.deepEqual(Object.keys((quiet.inputSchema as { properties: object }).properties), ["x"]);
  });

  it("takes an intent of the media types it says, a link of its forms, and tells agents how to link", () => {
    assert.equal(takes({ intent: "open-file", types: ["image/*"] }, "open-file", "image/png"), true);
    assert.equal(takes({ intent: "open-file", types: ["image/*"] }, "open-file", "text/plain"), false);
    assert.equal(takes({ intent: "open-file", types: [] }, "open-file", "text/plain"), true);
    assert.equal(takes({ intent: "open-file", types: ["image/*"] }, "open-file"), false);
    const notes = read(vectors.cases[1].toml.join("\n") + "\n");
    assert.deepEqual(linkOf(notes, "page/a%20b")?.[1], { id: "a b" });
    assert.equal(linkOf(notes, "nothing/here"), null);
    assert.match(told(notes), /^Use notes_add to keep a note\.\n\nLinks: whenever you refer/);
    assert.match(
      told(notes),
      /Each link names its Notes: `\?instance=<its id>` before any #, the id apps_mine gives\./,
    );
    assert.match(told(notes), /A link that names neither opens nothing\.$/);
  });

  it("says why a platform can't run it, by its lighthouse", () => {
    const at = (lighthouse: string): string | null => tooNew({ lighthouse, label: "Probe" }, "1.5");
    assert.equal(at(""), null);
    assert.equal(at("1.5"), null);
    assert.equal(at("1.0"), null);
    assert.equal(
      at("1.6"),
      "Probe needs Lighthouse's app protocol 1.6, and this Lighthouse speaks 1.5: update Lighthouse to run it.",
    );
    assert.equal(
      at("2.0"),
      "Probe is written for Lighthouse's app protocol 2.0, and this Lighthouse speaks 1.5: a different major version. " +
        "Update Lighthouse to run it.",
    );
    assert.match(at("0.9")!, /It needs updating to run here\.$/);
  });

  it("takes a setting's value as its type does, saying what it takes", () => {
    const s = read('name = "p"\n[[settings]]\nname = "theme"\ntype = "choice"\nchoices = ["light", "dark"]\n')
      .settings[0];
    assert.equal(settingValue(s, null), "light");
    assert.equal(settingValue(s, "dark"), "dark");
    assert.throws(() => settingValue(s, "blue"), { message: "theme: one of light, dark, not 'blue'" });
    const b = read('name = "p"\n[[settings]]\nname = "wrap"\ntype = "boolean"\n').settings[0];
    assert.throws(() => settingValue(b, 1), { message: "wrap: true or false, not 1" });
    const p = read('name = "p"\n[[settings]]\nname = "dir"\ntype = "path"\n').settings[0];
    assert.throws(() => settingValue(p, 1.5), { message: "dir: text, not float" });
    assert.throws(() => settingValue(p, "a\0b"), { message: "dir: not a path it takes" });
  });

  it("is read by the capability check as the Python's is", () => {
    const corner = read(
      'name = "probe"\n[panel]\nentry = "a.html"\nslot = "corner"\n[capabilities]\nreads = ["tool_call"]\n',
    );
    assert.match(installRefusal(checkedOf(corner), false)!, /the screen's corner slot \(\[panel\] slot\)/);
    assert.equal(installRefusal(checkedOf(corner), true), null);
    assert.equal(mayRead(checkedOf(corner), "tool_call"), true);
    assert.throws(() => check(checkedOf(corner), "notices.send", { title: "t" }), {
      message: /does not ask for .* \(capabilities\.notify\)/,
    });
  });
});
