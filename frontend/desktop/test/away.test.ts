// frontend/desktop/src/away.ts: the main window put out of sight, and shown again.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { putAway, putBack, type Hidable } from "../src/away.ts";

/** A window as macOS has it: leaving full screen takes a while -- asked to, it is out of it only as `settle()` is
 * called ('leave-full-screen' told then) -- and one asked into full screen meanwhile goes in once it is out. `now()`:
 * whether it shows and is in full screen; `did`: what was asked of it. */
function fake(full: boolean) {
  const did: string[] = [];
  let visible = true;
  let leaving = false;
  let then: (() => void) | null = null;
  let destroyed = false;
  const w: Hidable = {
    isDestroyed: () => destroyed,
    isFullScreen: () => full, // (true until it has left, as Electron says)
    setFullScreen: (f) => {
      did.push(f ? "full" : "unfull");
      if (f) full = true;
      else if (full) leaving = true;
    },
    hide: () => {
      did.push("hide");
      visible = false;
    },
    show: () => {
      did.push("show");
      visible = true;
    },
    once: (_e, f) => (then = f),
  };
  /** The window out of full screen at last: told so. */
  const settle = () => {
    assert.ok(leaving, "not leaving full screen");
    leaving = false;
    full = false;
    const f = then;
    then = null;
    f?.();
  };
  return { w, did, settle, now: () => ({ visible, full }), destroy: () => (destroyed = true) };
}

describe("the main window put out of sight", () => {
  test("not in full screen: hidden at once, shown again as it was", () => {
    const { w, did, now } = fake(false);
    putAway(w);
    assert.deepEqual(did, ["hide"]);
    assert.deepEqual(now(), { visible: false, full: false });
    putBack(w);
    assert.deepEqual(did, ["hide", "show"]);
    assert.deepEqual(now(), { visible: true, full: false });
  });

  test("in full screen: out of it first, hidden only then -- never hidden in its Space", () => {
    const { w, did, settle, now } = fake(true);
    putAway(w);
    assert.deepEqual(did, ["unfull"]);
    assert.deepEqual(now(), { visible: true, full: true });
    putAway(w); // (closed again on its way out)
    assert.deepEqual(did, ["unfull"]);
    settle();
    assert.deepEqual(did, ["unfull", "hide"]);
    assert.deepEqual(now(), { visible: false, full: false });
  });

  test("shown again: back in full screen if it was, once", () => {
    const { w, did, settle, now } = fake(true);
    putAway(w);
    settle();
    putBack(w);
    assert.deepEqual(did, ["unfull", "hide", "show", "full"]);
    assert.deepEqual(now(), { visible: true, full: true });
    putBack(w); // (its Dock icon clicked again, in sight)
    putBack(w);
    assert.deepEqual(did, ["unfull", "hide", "show", "full", "show", "show"]);
    assert.deepEqual(now(), { visible: true, full: true });
  });

  test("shown again while still leaving full screen: never hidden, back in full screen once out", () => {
    const { w, did, settle, now } = fake(true);
    putAway(w);
    putBack(w);
    putBack(w); // (its Dock icon again, meanwhile)
    assert.ok(!did.includes("full"), "asked into full screen while leaving it");
    settle();
    assert.ok(!did.includes("hide"));
    assert.deepEqual(
      did.filter((d) => d !== "show"),
      ["unfull", "full"],
    );
    assert.deepEqual(now(), { visible: true, full: true });
    putBack(w); // (and again, settled: nothing more asked of full screen)
    assert.deepEqual(
      did.filter((d) => d !== "show"),
      ["unfull", "full"],
    );
  });

  test("closed, shown, closed again while leaving full screen: hidden once out, back in full screen when shown", () => {
    const { w, did, settle, now } = fake(true);
    putAway(w);
    putBack(w);
    putAway(w);
    assert.deepEqual(now(), { visible: true, full: true }); // (nothing done yet: still leaving)
    settle();
    assert.deepEqual(
      did.filter((d) => d !== "show"),
      ["unfull", "hide"],
    );
    assert.deepEqual(now(), { visible: false, full: false });
    putBack(w);
    assert.deepEqual(now(), { visible: true, full: true });
  });

  test("closed again after it came back: out of full screen and hidden again", () => {
    const { w, settle, now } = fake(true);
    putAway(w);
    putBack(w);
    settle(); // back in full screen
    assert.deepEqual(now(), { visible: true, full: true });
    putAway(w);
    settle();
    assert.deepEqual(now(), { visible: false, full: false });
    putBack(w);
    assert.deepEqual(now(), { visible: true, full: true });
  });

  test("the app quit while it leaves full screen: nothing asked of a window that is gone", () => {
    const { w, did, settle, destroy } = fake(true);
    putAway(w);
    destroy();
    settle();
    assert.deepEqual(did, ["unfull"]);
  });
});
