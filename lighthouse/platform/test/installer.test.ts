// installer/'s finding, read only (application_layer/installer/finding.py's rules): apps found in LIGHTHOUSE_APPS_PATH's
// folders, the home's apps/ and Lighthouse's own, in that order -- a later one winning its name, in its first place; a
// manifest that can't be read, or asks a newer protocol, found broken with why; a second first party app asking a slot
// of the screen's own another has, broken; where each folder is; which are first party.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Finding } from "../src/installer/finding.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxi-")));
const app = (root: string, name: string, more = "") => {
  fs.mkdirSync(path.join(tmp, root, name), { recursive: true });
  fs.writeFileSync(
    path.join(tmp, root, name, "app.toml"),
    `name = "${name}"\nlabel = "${name}"\nversion = "1"\n${more}`,
  );
};

describe("the installer's finding", () => {
  it("finds the apps in order, the broken with why, one app a slot of the screen's own", () => {
    app("shipped", "chat", '[panel]\nentry = "p.html"\nslot = "agent"\n');
    fs.writeFileSync(path.join(tmp, "shipped", "chat", "p.html"), "");
    app("shipped", "pane2", '[panel]\nentry = "p.html"\nslot = "agent"\n');
    fs.writeFileSync(path.join(tmp, "shipped", "pane2", "p.html"), "");
    app("shipped", "notes");
    app("home/apps", "notes", 'description = "the home\'s"\n');
    app("path", "newer", 'lighthouse = "9.0"\n');
    app("path", "bad", "capabilities = 5\n");
    fs.mkdirSync(path.join(tmp, "path", "no-manifest"));
    const f = new Finding(path.join(tmp, "home"), path.join(tmp, "shipped"), {
      LIGHTHOUSE_APPS_PATH: path.join(tmp, "path"),
    });
    const { apps, broken } = f.found();
    assert.deepEqual([...apps.keys()], ["notes", "chat"]);
    assert.equal(apps.get("notes")?.description, ""); // (the home's first, Lighthouse's own after it: the last wins)
    assert.match(broken.get(path.join(tmp, "path", "newer")) ?? "", /9\.0/);
    assert.ok(broken.get(path.join(tmp, "path", "bad")));
    assert.equal(
      broken.get(path.join(tmp, "shipped", "pane2")),
      "pane2 asks for the screen's agent slot, which chat has: one app a slot",
    );
    assert.equal(f.origin(path.join(tmp, "home", "apps", "notes")), "home");
    assert.equal(f.origin(path.join(tmp, "shipped", "chat")), "lighthouse");
    assert.equal(f.origin(path.join(tmp, "path", "bad")), "path");
    assert.ok(f.firstParty(apps.get("chat")!));
    assert.deepEqual(f.shippedNames(), ["chat", "notes", "pane2"]);
    const first = f.found();
    assert.equal(f.found(), first); // (found once; again after forget())
    f.forget();
    assert.notEqual(f.found(), first);
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("(1.14) refuses an app naming its tools as written that isn't first party, or with a name taken", () => {
    const at = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gxe-")));
    const put = (root: string, name: string, more: string) => {
      fs.mkdirSync(path.join(at, root, name), { recursive: true });
      fs.writeFileSync(path.join(at, root, name, "app.toml"), `name = "${name}"\nlabel = "${name}"\n${more}`);
    };
    const tool = (n: string) => `[[tools]]\nname = "${n}"\ndescription = "d"\nrespond = false\n`;
    put("shipped", "notes", tool("add")); // agents see notes_add
    put("shipped", "own", 'exact_tool_names = true\naccess = "all"\n' + tool("apps_list"));
    put("shipped", "core", "exact_tool_names = true\n" + tool("lighthouse_exec"));
    put("shipped", "theirs", "exact_tool_names = true\n" + tool("notes_add"));
    put("shipped", "prefix", "exact_tool_names = true\n" + tool("notes_more"));
    put("shipped", "twin", "exact_tool_names = true\n" + tool("apps_list"));
    put("path", "outside", "exact_tool_names = true\n" + tool("outside_tool"));
    const f = new Finding(
      path.join(at, "home"),
      path.join(at, "shipped"),
      { LIGHTHOUSE_APPS_PATH: path.join(at, "path") },
      () => ["lighthouse_exec", "actors_send"],
    );
    const { apps, broken } = f.found();
    assert.deepEqual([...apps.keys()].sort(), ["notes"]);
    const why = (root: string, name: string) => broken.get(path.join(at, root, name));
    assert.equal(
      why("shipped", "core"),
      "core names its tools as written, and lighthouse_exec is one of the platform's own tools",
    );
    assert.equal(why("shipped", "theirs"), "theirs names its tools as written, and notes_add is notes's tool");
    assert.equal(
      why("shipped", "prefix"),
      "prefix names its tools as written, and notes_more starts with the app notes's name, whose tools agents call so",
    );
    // two first party apps with one name as written: neither kept (which one an agent's call meant can't be told)
    assert.equal(why("shipped", "own"), "own names its tools as written, and apps_list is twin's tool too");
    assert.equal(why("shipped", "twin"), "twin names its tools as written, and apps_list is own's tool too");
    assert.equal(
      why("path", "outside"),
      "outside names its tools as written (exact_tool_names), which only an app that comes with Lighthouse may",
    );
    fs.rmSync(at, { recursive: true, force: true });
  });
});
