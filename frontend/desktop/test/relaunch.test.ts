// frontend/desktop/src/relaunch.ts: the app's code hashed and watched, the windows kept across a relaunch.
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import { codeOf, keepReopen, Presses, REOPEN_FRESH, STALE_HOLD, takeReopen, watchCode } from "../src/relaunch.ts";

const root = mkdtempSync(path.join(os.tmpdir(), "ag-desktop-relaunch-"));
after(() => rmSync(root, { recursive: true, force: true }));
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

function built(name: string, files: Record<string, string>): string {
  const dir = path.join(root, name);
  for (const [f, text] of Object.entries(files)) {
    mkdirSync(path.dirname(path.join(dir, f)), { recursive: true });
    writeFileSync(path.join(dir, f), text);
  }
  return dir;
}

describe("the app's code", () => {
  test("one hash of its files, by their paths and bytes", () => {
    const a = built("a", { "main.js": "one", "sub/x.js": "two" });
    const b = built("b", { "main.js": "one", "sub/x.js": "two" });
    assert.equal(codeOf(a), codeOf(b));
    writeFileSync(path.join(b, "sub/x.js"), "three");
    assert.notEqual(codeOf(a), codeOf(b));
    const c = built("c", { "main.js": "one", "sub/y.js": "two" }); // (the same bytes in another file)
    assert.notEqual(codeOf(a), codeOf(c));
    assert.equal(typeof codeOf(path.join(root, "none")), "string"); // (no folder: a hash still)
  });

  test("watched: told once a build has settled with other code -- never for the same code written again", async () => {
    const dir = built("w", { "main.js": "one", "preload.cjs": "p" });
    const running = codeOf(dir);
    let told = 0;
    const stop = watchCode(dir, running, () => told++, 150);
    writeFileSync(path.join(dir, "main.js"), "one"); // the same code, built again
    await wait(400);
    assert.equal(told, 0);
    writeFileSync(path.join(dir, "main.js"), "two"); // a build, file by file
    await wait(50);
    writeFileSync(path.join(dir, "preload.cjs"), "q");
    await wait(60);
    assert.equal(told, 0); // (still settling)
    await wait(400);
    assert.equal(told, 1);
    writeFileSync(path.join(dir, "main.js"), "three"); // (told once: no more after)
    await wait(400);
    assert.equal(told, 1);
    stop();
  });
});

describe("the windows kept across a relaunch", () => {
  const bounds = { x: 10, y: 20, width: 640, height: 480 };
  const spec = { kind: "item", group: "g", item: "ch1", task: "g\u0000ch1" } as const;

  test("kept, then taken once, as they were", () => {
    const file = path.join(root, "reopen.json");
    const kept = {
      at: 1000,
      servers: [{ origin: "http://127.0.0.1:5000", bounds }],
      items: [{ of: "", spec, bounds }],
    };
    keepReopen(file, kept);
    assert.deepEqual(takeReopen(file, 2000), kept);
    assert.equal(existsSync(file), false);
    assert.equal(takeReopen(file, 2000), null);
  });

  test("none from a list too old, from the future, or not one; what is not a window left out", () => {
    const file = path.join(root, "reopen2.json");
    keepReopen(file, { at: 1000, servers: [], items: [{ of: "", spec, bounds }] });
    assert.equal(takeReopen(file, 1000 + REOPEN_FRESH + 1), null);
    keepReopen(file, { at: 5000, servers: [], items: [] });
    assert.equal(takeReopen(file, 1000), null);
    writeFileSync(file, "not json");
    assert.equal(takeReopen(file, 1000), null);
    writeFileSync(
      file,
      JSON.stringify({
        at: 1000,
        servers: [{ origin: 3, bounds }],
        items: [
          { of: "", spec, bounds: { x: 1 } },
          { of: "", spec, bounds },
        ],
      }),
    );
    assert.deepEqual(takeReopen(file, 1000), { at: 1000, servers: [], items: [{ of: "", spec, bounds }] });
  });
});

// (Electron's before-mouse-event as it comes: a type and a button, never modifiers)
describe("the button held in a window's page: no relaunch meanwhile", () => {
  test("pressed and dragged: held through its moves with the button held, let go at its release", () => {
    const p = new Presses();
    p.seen(1, { type: "mouseMove", button: "none" });
    assert.equal(p.any, false);
    p.seen(1, { type: "mouseDown", button: "left" });
    assert.equal(p.any, true);
    for (let i = 0; i < 3; i++) p.seen(1, { type: "mouseMove", button: "left" }); // (AppKit's LeftMouseDragged)
    assert.equal(p.any, true);
    p.seen(1, { type: "mouseUp", button: "left" });
    assert.equal(p.any, false);
  });
  test("a move with the button up: let go (its release never seen)", () => {
    const p = new Presses();
    p.seen(1, { type: "mouseDown", button: "left" });
    p.seen(1, { type: "mouseMove", button: "left" });
    p.seen(1, { type: "mouseMove", button: "none" });
    assert.equal(p.any, false);
  });
  test("a leave, an enter, the wheel, another button's say nothing", () => {
    const p = new Presses();
    p.seen(1, { type: "mouseDown", button: "left" });
    p.seen(1, { type: "mouseLeave", button: "none" }); // (no button, held or not)
    p.seen(1, { type: "mouseEnter", button: "none" });
    p.seen(1, { type: "mouseWheel", button: "none" });
    p.seen(1, { type: "mouseUp", button: "right" });
    assert.equal(p.any, true);
    const q = new Presses();
    q.seen(1, { type: "mouseDown", button: "right" }); // (a right-click: no drag of the page's)
    assert.equal(q.any, false);
  });
  test("each window its own; let go where no page hears it (a native page), none held; a window gone, forgotten", () => {
    const p = new Presses();
    p.seen(1, { type: "mouseDown", button: "left" });
    p.seen(2, { type: "mouseDown", button: "left" });
    p.seen(2, { type: "mouseUp", button: "left" });
    assert.equal(p.any, true);
    p.letGo();
    assert.equal(p.any, false);
    p.seen(3, { type: "mouseDown", button: "left" });
    p.forget(3);
    assert.equal(p.any, false);
  });
  test("held with nothing held seen for STALE_HOLD (its release never seen): no longer counted, till a held move", () => {
    const clock = { t: 0 };
    const p = new Presses(() => clock.t);
    p.seen(1, { type: "mouseDown", button: "left" });
    clock.t = 59_000;
    assert.equal(p.any, true);
    clock.t = 61_000;
    assert.equal(STALE_HOLD, 60_000);
    assert.equal(p.any, false);
    p.seen(1, { type: "mouseMove", button: "left" }); // (held again: renewed)
    assert.equal(p.any, true);
    clock.t = 61_000 + 59_000;
    assert.equal(p.any, true);
    clock.t = 61_000 + 61_000;
    assert.equal(p.any, false);
  });
});
