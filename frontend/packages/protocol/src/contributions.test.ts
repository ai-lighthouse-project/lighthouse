// The interface's vectors of contributions (lighthouse/platform/protocols/vectors/contributions.json),
// run against the protocol's: a `when` at a point refused or not (whenRefusal), and a command's target as its handler
// is given it, or invalid (targetOf).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { answeredLink, MANIFEST_SCHEMA, MENU_POINTS, POINTS, targetOf, whenRefusal } from "./index.ts";

const VECTORS = path.resolve(
  import.meta.dirname,
  "../../../../lighthouse/platform/protocols/vectors/contributions.json",
);
interface Vectors {
  when: { about: string; when: string; point: string; refused?: boolean }[];
  targets: { about: string; point: string; target: unknown; given?: unknown; result?: string }[];
}
const vectors = JSON.parse(fs.readFileSync(VECTORS, "utf8")) as Vectors;

/** What targetOf says of a case: what it gives, or "invalid". */
function given(point: string, target: unknown): unknown {
  try {
    return targetOf(point, target);
  } catch (e) {
    return (e as { kind?: string }).kind;
  }
}

describe("the contributions' vectors", () => {
  it("refuses each `when` that is none at its point", () => {
    for (const c of vectors.when) assert.equal(!!whenRefusal(c.when, c.point), !!c.refused, c.about);
  });

  it("gives each target as its handler is given it, or refuses it as invalid", () => {
    assert.ok(vectors.targets.length > 5);
    for (const c of vectors.targets) assert.deepEqual(given(c.point, c.target), c.result ?? c.given, c.about);
  });
});

describe("the contribution points", () => {
  it("are the manifest's: a [[menus]] entry's `on` is a point with a menu", () => {
    assert.deepEqual(MENU_POINTS, MANIFEST_SCHEMA.$defs.menu.properties.on.enum);
    assert.ok(!(MENU_POINTS as readonly string[]).includes("palette") && "palette" in POINTS);
  });

  it("say why a `when` or a target is refused, as the Python does", () => {
    assert.equal(whenRefusal("status ==", "task"), "at 10: a value after ==: 'text', a number, true or false");
    assert.equal(whenRefusal("actors 1.0", "task"), 'at 8: 1.0 after a whole `when`: "&&" or "||" between its parts');
    assert.equal(whenRefusal("actors @ 1", "task"), "at 7: ' @ 1' is not part of a `when`");
    assert.equal(whenRefusal("x", "palette"), "x: not a fact of palette (its facts: none)");
    assert.throws(() => targetOf("nowhere", {}), { message: /^'nowhere': not a contribution point \(actor\.row, / });
    assert.throws(() => targetOf("task", []), { message: "a target is an object, {point, ...}, not list" });
    assert.throws(() => targetOf("task", { point: "tab" }), { message: "a target of 'tab', not of 'task'" });
  });

  it("open the place in its own app a command's answer names, and nothing else", () => {
    assert.equal(answeredLink("box", { link: "ag://box/task/g/t3" }), "ag://box/task/g/t3");
    assert.equal(answeredLink("box", { link: "ag://other/x" }), null); // (another app's: not its to open)
    assert.equal(answeredLink("box", { link: "https://example.com" }), null);
    assert.equal(answeredLink("box", "ag://box/x"), null);
    assert.equal(answeredLink("box", null), null);
  });
});
