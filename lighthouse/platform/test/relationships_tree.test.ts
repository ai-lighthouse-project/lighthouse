// relationships/, the part relationships.test.ts has no room for: the list's tree, and the shared helpers (text, arguments, order, times).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { fileIn, mk } from "./list_view.ts";
import { Tree } from "../src/relationships/tree/walk.ts";
import { compare } from "../src/shared/order.ts";
import { isoMicros } from "../src/shared/clock.ts";
import { linesOf, oneLine, quoted } from "../src/shared/text.ts";
import { whole } from "../src/shared/arguments.ts";
import { platform } from "./relationships_home.ts";

describe("the list's tree", () => {
  it("scopes: a folder's agents, whatever their group, and the coordinators under it; a group's, its own", () => {
    const { places } = platform();
    const paper = mk({ places }, "Paper");
    const figs = mk({ places }, "Figures", paper);
    fileIn({ places }, ["c1", "h1"], figs); // h1: h's
    fileIn({ places }, ["app:w1"], paper); // an app window filed there: not an agent, so in no scope
    const t = new Tree(places.kept.read(), ["g", "h", "self:c9"], {});
    const crews = { boss: "group:g", fig: `folder:${figs}`, pap: `folder:${paper}` };
    const member = { boss: "g", fig: "g", pap: "g" };
    assert.deepEqual(t.scope(`folder:${paper}`, crews, member, "pap"), {
      all: false,
      groups: [],
      agents: ["c1", "h1", "fig", "pap"], // its actors; the coordinators under it, and its own
      label: "Paper",
    });
    assert.deepEqual(t.scope(`folder:${figs}`, crews, member, "fig").agents, ["c1", "h1", "fig"]);
    assert.deepEqual(t.scope("group:g", crews, member, "boss").groups, ["g"]);
    assert.deepEqual(t.scope("all", crews, { ...member, c9: "self:c9" }), {
      all: true,
      groups: [],
      agents: ["c9"],
      label: "list root",
    });
    assert.deepEqual(t.path(`folder:${figs}`), ["all", `folder:${paper}`, `folder:${figs}`]);
    assert.equal(t.label(`folder:${figs}`), "Paper/Figures");
    assert.equal(t.path("folder:999"), null);
    assert.deepEqual(t.path(`groups:${paper}`), ["all", `folder:${paper}`], "a folder of groups' name: its folder's");
  });

  it("holds tasks as leaves: their agents and app windows, where they sit, their name", async () => {
    const { places } = platform();
    const paper = mk({ places }, "Paper");
    fileIn({ places }, ["c1", "c2", "app:w1"], paper);
    const tid = places.tasksKept.add("g", "c1", ["c2", "app:w1"], "Intro");
    const t = new Tree(places.kept.read(), ["g"], {});
    const node = t.taskOf("g", "c2");
    assert.equal(node, `task:${tid}`);
    assert.equal(t.taskOf("g", "c3"), null);
    assert.deepEqual(t.actorsOf(node as string).sort(), ["c1", "c2"]);
    assert.deepEqual(t.windowsOf(node as string), ["w1"]);
    assert.deepEqual(t.path(node), ["all", `folder:${paper}`, `task:${tid}`]);
    assert.equal(t.groupOf(node as string), "g");
    assert.equal(t.label(node), "Intro");
    assert.equal(t.path("task:999"), null);
    assert.deepEqual((await places.tree()).windowsOf(node as string), ["w1"]);
  });
});

describe("the shared helpers: text, arguments, order, times", () => {
  it("say and read values plainly", () => {
    assert.equal(oneLine("  a   b\t\n"), "a b");
    assert.equal(quoted("it's"), `"it's"`);
    assert.equal(quoted(["a", null, true]), '["a",null,true]');
    assert.equal(whole(" 12 "), 12);
    assert.throws(() => whole("x"), { name: "ValueError", message: 'not a whole number: "x"' });
    assert.ok(compare("a", "b") < 0 && compare("b", "a") > 0 && compare("a", "a") === 0);
    assert.equal(isoMicros(1_700_000_000_000_000), "2023-11-14T22:13:20+00:00");
    assert.equal(isoMicros(1_700_000_000_000_001), "2023-11-14T22:13:20.000001+00:00");
    assert.deepEqual(linesOf("a\r\nb\n\nc\n"), ["a", "b", "", "c"]);
  });
});
