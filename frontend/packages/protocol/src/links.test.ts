// The interface's vectors of links (lighthouse/platform/protocols/vectors/wire.json's "links"), run
// against the protocol's: each `ag://` link read, each path matched to a form, each bad form refused, each link built,
// each link to an actor read and built.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import {
  actorHref,
  actorId,
  folderHref,
  folderPath,
  href,
  linkForm,
  linksTold,
  matchLink,
  paneHref,
  parseHref,
} from "./index.ts";

const VECTORS = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols/vectors/wire.json");
interface Links {
  parse: { href: string; result: Record<string, string> | null }[];
  match: { form: string; path: string; values: Record<string, string> | null }[];
  bad_forms: string[];
  href: { app: string; path: string; part: string; instance: string; href: string }[];
  actors: { href: string; id: string | null }[];
  actor_href: { id: string; href: string }[];
  panes: { app: string; instance: string; href: string }[];
  folders: { href: string; path: string[] | null }[];
  folder_href: { path: string; href: string }[];
}
const links = (JSON.parse(fs.readFileSync(VECTORS, "utf8")) as { links: Links }).links;

describe("the links' vectors", () => {
  it("reads each link, matches each path, refuses each bad form and builds each link", () => {
    for (const c of links.parse) assert.deepEqual(parseHref(c.href), c.result, c.href);
    for (const c of links.match) assert.deepEqual(matchLink(linkForm(c.form), c.path), c.values, `${c.form} ${c.path}`);
    for (const bad of links.bad_forms) assert.throws(() => linkForm(bad), Error, bad);
    for (const c of links.href) assert.equal(href(c.app, c.path, c.part, c.instance), c.href);
  });

  it("reads each link to an actor, and builds it", () => {
    for (const c of links.actors) assert.equal(actorId(c.href), c.id, c.href);
    for (const c of links.actor_href) {
      assert.equal(actorHref(c.id), c.href);
      assert.equal(actorId(c.href), c.id);
    }
  });

  it("builds each link to an app's pane, and reads each link to a folder, and builds it", () => {
    for (const c of links.panes) {
      assert.equal(paneHref(c.app, c.instance), c.href);
      assert.deepEqual(parseHref(c.href), { app: c.app, path: "", part: "", instance: c.instance });
    }
    for (const c of links.folders) assert.deepEqual(folderPath(c.href), c.path, c.href);
    for (const c of links.folder_href) {
      assert.equal(folderHref(c.path), c.href);
      assert.deepEqual(folderPath(c.href), c.path.replace(/^\/+|\/+$/g, "").split("/"));
    }
  });
});

describe("links", () => {
  it("refuse a bad form saying why, as the Python does", () => {
    assert.throws(() => linkForm("page/<a>/<a>"), { message: "'page/<a>/<a>': <a> twice" });
    assert.throws(() => linkForm("page/a b"), {
      message: "'page/a b': 'a b' is neither a word (letters, digits, . _ ~ -) nor a <name>",
    });
    assert.throws(() => linkForm("page/<id>", "", true), {
      message: "paths: for 'file/<path...>' only, the form a file's path is opened by",
    });
    assert.throws(() => linkForm("p", "x".repeat(401)), { message: "about: at most 400 characters" });
  });

  it("read and build as urllib does: a % that starts no byte kept, every byte but a word's quoted", () => {
    assert.deepEqual(matchLink(linkForm("p/<v>"), "p/100%"), { v: "100%" });
    assert.deepEqual(matchLink(linkForm("p/<v>"), "p/%E2%9C"), { v: "�" });
    assert.equal(href("files", "file/a!b(c)*'.txt"), "ag://files/file/a%21b%28c%29%2A%27.txt");
    assert.deepEqual(parseHref("ag://notes/x?instance=&instance=i2&instance=i3")?.instance, "i2");
  });

  it("tell agents how to link to an app", () => {
    const m = { name: "notes", label: "Notes", instances: "one", links: [linkForm("page/<id>", "a page")] };
    assert.equal(
      linksTold(m),
      "Links: whenever you refer to one of these in a reply (or in another app), link it -- " +
        "`[its name](ag://notes/page/<id>?instance=<its id>)`, in one of these forms -- so the user opens it in " +
        "Notes with a click, rather than looking for it:\n- `ag://notes/page/<id>`: a page\n" +
        "Each link names its Notes: `?instance=<its id>` before any #, the id apps_mine gives. " +
        "A link that names neither opens nothing.",
    );
    assert.match(
      linksTold({ ...m, label: "Browser", instances: "many" }),
      /the id apps_mine gives\. For a new Browser instead, `\?new=1&machine=<machine>`: `local` \(where you run\), or a Lighthouse or machine by its name\. A link that names neither opens nothing\.$/,
    );
    assert.match(
      linksTold({ ...m, label: "Notepad", instances: "per-folder" }),
      /the id apps_mine gives\. For one on a machine instead, `\?new=1&machine=<machine>`: `local` \(where you run\), or a Lighthouse or machine by its name -- a new Notepad, or the one open there for that folder \(Notepad keeps one per folder\)\. A link that names neither opens nothing\.$/,
    );
    assert.equal(linksTold({ ...m, links: [] }), "");
  });
});
