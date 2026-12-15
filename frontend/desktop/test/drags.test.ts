// frontend/desktop/src/drags.ts: a drag out of a window, as Chrome's tab is -- what the page says of it, checked, and
// the pointer followed: the snapshot under it once it is out, put away back inside, the following over however it ends.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import {
  dragAskOf,
  Follower,
  heldAt,
  keptOn,
  LET_GO_WAIT,
  letGoBy,
  MAX_FOLLOW,
  within,
  type Point,
} from "../src/drags.ts";
import type { Bounds } from "../src/windows.ts";

const spec = { kind: "item", group: "demo", item: "ch1", task: "demo\u0000ch1" };
const around = { l: 260, t: 80, r: 0, b: 0 };
const ask = { spec, shot: { x: 10, y: 20, w: 300, h: 200 }, hold: { x: 40, y: 12 }, size: { w: 300, h: 200 }, around };

describe("what the page says of a drag", () => {
  test("kept: its spec, the part to picture, where the pointer holds it, its size, how much window is around it", () => {
    assert.deepEqual(dragAskOf(ask), ask);
    assert.deepEqual(dragAskOf({ ...ask, shot: null }), { ...ask, shot: null });
    // (29.2's page said nothing of what is around: nothing)
    assert.deepEqual(dragAskOf({ ...ask, around: undefined }), { ...ask, around: { l: 0, t: 0, r: 0, b: 0 } });
  });
  test("anything else: none", () => {
    for (const bad of [
      null,
      { ...ask, spec: { kind: "item" } },
      { ...ask, hold: { x: "1", y: 2 } },
      { ...ask, size: { w: 0, h: 10 } },
      { ...ask, size: { w: 1e9, h: 10 } },
      { ...ask, shot: { x: 1, y: 2, w: NaN, h: 3 } },
    ])
      assert.equal(dragAskOf(bad), null, JSON.stringify(bad));
  });
});

describe("where its snapshot goes", () => {
  test("the point held kept under the pointer, in whole points", () => {
    assert.deepEqual(heldAt({ x: 500.4, y: 300 }, { x: 40, y: 12 }, { width: 300, height: 200 }), {
      x: 460,
      y: 288,
      width: 300,
      height: 200,
    });
  });
  test("let go past a display's edge: kept whole on it, as far as it fits", () => {
    const area = { x: 0, y: 25, width: 1440, height: 875 };
    assert.deepEqual(keptOn({ x: 1300, y: 10, width: 300, height: 200 }, area), { x: 1140, y: 25, width: 300, height: 200 });
    assert.deepEqual(keptOn({ x: -50, y: 800, width: 2000, height: 200 }, area), { x: 0, y: 700, width: 1440, height: 200 });
  });
  test("a point is within bounds from their top left to short of their far edges", () => {
    const b = { x: 0, y: 0, width: 10, height: 10 };
    assert.ok(within(b, { x: 0, y: 9 }));
    assert.ok(!within(b, { x: 10, y: 5 }));
  });
});

/** A Follower over a window at `from`, the pointer where `at` says, what it tells kept. */
function followed(from: Bounds | null = { x: 0, y: 0, width: 800, height: 600 }) {
  const said: string[] = [];
  const env = { at: { x: 100, y: 100 } as Point | null, from, time: 0 };
  const f = new Follower(
    { x: 40, y: 12 },
    { width: 300, height: 200 },
    {
      cursor: () => env.at,
      source: () => env.from,
      out: (p) => said.push(`out ${p.x},${p.y}`),
      back: () => said.push("back"),
      gone: () => said.push("gone"),
    },
    () => env.time,
  );
  return { f, env, said };
}

describe("the pointer followed", () => {
  test("nothing told while it stays inside the window it came from", () => {
    const { f, said } = followed();
    f.tick();
    f.tick();
    assert.deepEqual(said, []);
    assert.equal(f.outside, false);
  });
  test("out: the snapshot under it, told once per place; back inside: put away; out again: under it again", () => {
    const { f, env, said } = followed();
    env.at = { x: 900, y: 100 };
    f.tick();
    f.tick(); // (the same place: not told again)
    env.at = { x: 950, y: 120 };
    f.tick();
    assert.deepEqual(f.place, { x: 910, y: 108, width: 300, height: 200 });
    env.at = { x: 400, y: 100 };
    f.tick();
    f.tick();
    env.at = { x: 900, y: 100 };
    f.tick();
    assert.deepEqual(said, ["out 860,88", "out 910,108", "back", "out 860,88"]);
  });
  test("no pointer to be had (a test's, played as none): over the window it came from -- the snapshot put away", () => {
    const { f, env, said } = followed();
    env.at = { x: 900, y: 100 };
    f.tick();
    env.at = null;
    f.tick();
    assert.deepEqual(said, ["out 860,88", "back"]);
  });
  test("the window it came from gone (closed, hidden, no longer in front): over, told once, never looked at again", () => {
    const { f, env, said } = followed();
    env.at = { x: 900, y: 100 };
    f.tick();
    env.from = null;
    f.tick();
    f.tick();
    assert.deepEqual(said, ["out 860,88", "gone"]);
    assert.equal(f.following, false);
  });
  test("followed too long: given up", () => {
    const { f, env, said } = followed();
    f.start(1_000_000);
    env.time = MAX_FOLLOW + 1;
    f.tick();
    assert.deepEqual(said, ["gone"]);
    assert.equal(f.following, false);
  });
  test("stopped: its timer gone, nothing told after", async () => {
    const { f, env, said } = followed();
    f.start(1);
    f.stop();
    env.at = { x: 900, y: 100 };
    await new Promise((r) => setTimeout(r, 10));
    f.tick();
    assert.deepEqual(said, []);
    assert.equal(f.following, false);
  });
});

describe("its button let go, the page saying nothing of it", () => {
  test("a window's mouse event says so: the left button's release, or a move with it not held", () => {
    assert.equal(letGoBy({ type: "mouseUp", button: "left" }), true);
    assert.equal(letGoBy({ type: "mouseMove", button: "none" }), true); // (macOS's MouseMoved: nothing held)
    assert.equal(letGoBy({ type: "mouseMove" }), true);
    // held: still dragged (AppKit's LeftMouseDragged, in or out of the window; a test's, played)
    assert.equal(letGoBy({ type: "mouseMove", button: "left" }), false);
    // a leave carries no button, held or not: it says nothing (nor an enter, a press, the wheel, another button's)
    assert.equal(letGoBy({ type: "mouseLeave", button: "none" }), false);
    assert.equal(letGoBy({ type: "mouseEnter", button: "none" }), false);
    assert.equal(letGoBy({ type: "mouseDown", button: "left" }), false);
    assert.equal(letGoBy({ type: "mouseWheel", button: "none" }), false);
    assert.equal(letGoBy({ type: "mouseUp", button: "right" }), false);
    assert.equal(letGoBy({ type: "mouseUp", button: "none" }), false);
  });
  test("let go inside the window: the pointer going out after shows no snapshot, and the following ends", () => {
    const { f, env, said } = followed();
    f.tick();
    env.time = 100;
    f.letGo();
    env.at = { x: 900, y: 100 }; // (out, nothing held: what left a snapshot coming up for minutes)
    f.tick();
    env.time = 100 + LET_GO_WAIT;
    f.tick();
    assert.deepEqual(said, []);
    env.time = 101 + LET_GO_WAIT;
    f.tick();
    f.tick();
    assert.deepEqual(said, ["gone"]);
    assert.equal(f.following, false);
  });
  test("let go out of the window: the snapshot kept where it was let go (the window opened there), till the end", () => {
    const { f, env, said } = followed();
    env.at = { x: 900, y: 100 };
    f.tick();
    f.letGo();
    env.at = { x: 950, y: 120 };
    f.tick();
    env.at = { x: 400, y: 100 };
    f.tick();
    assert.deepEqual(said, ["out 860,88"]);
    assert.deepEqual(f.place, { x: 860, y: 88, width: 300, height: 200 });
    env.time = LET_GO_WAIT + 1;
    f.tick();
    assert.deepEqual(said, ["out 860,88", "gone"]);
  });
  test("ended by its page first: nothing told after, let go or not", () => {
    const { f, env, said } = followed();
    f.letGo();
    f.stop();
    f.letGo();
    env.time = LET_GO_WAIT + 1;
    f.tick();
    assert.deepEqual(said, []);
  });
  test("let go twice: waited from the first", () => {
    const { f, env, said } = followed();
    f.letGo();
    env.time = LET_GO_WAIT;
    f.letGo();
    env.time = LET_GO_WAIT + 1;
    f.tick();
    assert.deepEqual(said, ["gone"]);
  });
});
