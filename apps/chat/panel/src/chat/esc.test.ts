// Esc in Chat, and a message the harness took back (esc.ts): when the page may type Esc into an actor's terminal -- the
// system tier's agents.interrupt, through the page's `lighthouse`, played by a fake Lighthouse (@lighthouse/kit/testing) -- when
// the message taken back is still in the harness's box untouched, and how it is put in Chat's message box and taken out
// again. (These were tests/test_platform_esc.py's EscTest, on the old page's code.)
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import { failure } from "@lighthouse/protocol";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { actorOf, askOf, currentOf, fakeLighthouse, openingOf, sessionOf } from "../core/api/testing";
import { change, chatOf, useActors } from "./actors";
import { useChatData } from "./data";
import { drafts, keepDraft } from "./drafts";
import { canInterrupt, escOver, interrupt, refill, startingMenu, untouched } from "./esc";
import { chatView } from "./testing";
import type { Actor } from "./types";

const A = "g\u0000s";
const TAKEN = { text: "and the columns?", at: 100.0, since: 50.0 };

function actor(
  status = "running",
  {
    terminal = true,
    starting = false,
    taken = null as typeof TAKEN | null,
    stopped_at = null as number | null,
    pid = null as number | null,
  } = {},
): Actor {
  return actorOf("s", {
    status,
    taken_back: taken,
    session: sessionOf({ session_id: "s", terminal, status: starting ? "starting" : "terminal", stopped_at, pid }),
  });
}

let fake: FakeLighthouse;
// the page's own message box for the actor (not React's): what it shows, as the page puts it there
let box: string;
const boxed = (t: string) => {
  box = t;
};
const put = (info: Actor) => {
  refill(A, info, boxed);
  return [box, drafts()[A] || ""];
};
const type = (t: string) => {
  box = t;
  keepDraft(A, t);
};
/** A reload: the box and the drafts as a new page has them -- what was put kept in the tab, as drafts are. */
const reload = () => {
  box = "";
  sessionStorage.removeItem("ag-platform-drafts");
  keepDraft(A, "");
};

beforeEach(() => {
  sessionStorage.clear();
  useActors.setState({ all: new Map() });
  useChatData.setState({ views: new Map() });
  keepDraft(A, "");
  box = "";
  fake = fakeLighthouse();
});

describe("Esc", () => {
  it("goes only to an agent at work in a terminal the platform runs", () => {
    expect(
      [
        actor("running"),
        actor("asking"),
        actor("idle"), // a build of its context: still idle
        { ...actor("idle"), building: true } as Actor,
        actor("running", { terminal: false }), // no terminal of the platform's
        actor("running", { starting: true }), // starting: Esc is "No" to trust
        actor("running", { terminal: false, pid: 42 }), // run headless by the platform: its driver stops it
      ].map((a) => canInterrupt(A, a)),
    ).toEqual([true, true, false, false, false, false, true]);
    // its message sent, not yet stored: the view has the turn opening
    useChatData.getState().take(A, {
      ...chatView([]),
      opening: openingOf("hi", { began: 1, seen: true }),
      current: currentOf({ state: "opening", turn: "opening" }),
    });
    expect(canInterrupt(A, actor("idle"))).toBe(true);
    // or a message sent from here into its terminal, pending
    useChatData.setState({ views: new Map() });
    change(A, () => ({ sends: [{ cid: "p1", text: "hi", at: 1, ran: true }] }));
    expect(canInterrupt(A, actor("idle"))).toBe(true);
  });

  it("is sent once a second, as agents.interrupt", async () => {
    const say = vi.fn();
    expect(interrupt(A, actor("running"), say)).toBe(true);
    expect(fake.made("agents.interrupt")).toEqual([{ channel: "s" }]);
    expect(interrupt(A, actor("running"), say)).toBe(false);
    expect(interrupt(A, actor("idle"), say)).toBe(false);
    expect(fake.calls.length).toBe(1);
    expect(chatOf(A).interrupting).not.toBeNull();
    await Promise.resolve();
    expect(say).not.toHaveBeenCalled();
    expect(fake.refused).toEqual([]); // the page's to make: the compositor's, any agent of the home
  });

  it("shows nothing stopping where its card is a menu its harness shows as it starts: that Esc is not typed", async () => {
    const at = (menu: boolean) =>
      ({ ...actor("asking"), asking: askOf({ kind: "dialog", menu, title: "Update available" }) }) as Actor;
    const say = vi.fn();
    expect([startingMenu(at(true)), startingMenu(at(false)), startingMenu(actor("asking"))]).toEqual([
      true,
      false,
      false,
    ]);
    expect(interrupt(A, at(true), say)).toBe(true); // still sent: it takes back what waits to be typed
    expect(fake.made("agents.interrupt")).toEqual([{ channel: "s" }]);
    expect(chatOf(A).interrupting).toBeNull(); // no "Interrupting…"
    await Promise.resolve();
    expect(say).not.toHaveBeenCalled();
    // a dialog asked once it has started (no `menu`: a permission, a menu the reader opened in its terminal) --
    // or a question -- shows it as before
    expect(interrupt(A, at(false), say)).toBe(true);
    expect(chatOf(A).interrupting).not.toBeNull();
    change(A, () => ({ interrupting: null }));
    expect(interrupt(A, actor("asking"), say)).toBe(true);
    expect(chatOf(A).interrupting).not.toBeNull();
  });

  it("is over once the turn it was sent for is, or once a later turn begins", () => {
    useChatData.getState().take(A, chatView([], { current: currentOf({ state: "working", turn: 3 }) }));
    expect(interrupt(A, actor("running"), vi.fn())).toBe(true);
    expect(chatOf(A).interruptingTurn).toBe(3); // the latest turn as it was sent
    expect(escOver(currentOf({ state: "working", turn: 3 }), 3)).toBe(false); // still stopping it
    expect(escOver(currentOf({ state: "stopped", turn: 3 }), 3)).toBe(true);
    // Claude Code, stopped with a message queued, sends it at once: that turn goes on, nothing stopping it
    expect(escOver(currentOf({ state: "working", turn: 4 }), 3)).toBe(true);
    // sent as a turn opened (no number yet): over once it is, as before
    expect(escOver(currentOf({ state: "working", turn: 0 }), null)).toBe(false);
    expect(escOver(currentOf({ state: "done", turn: 0 }), null)).toBe(true);
    expect(escOver(null, 3)).toBe(false);
  });

  it("says why, where Lighthouse refuses it, and may be sent again at once", async () => {
    fake.answers["agents.interrupt"] = () => {
      throw failure("refused", "s is not at work: no turn to stop");
    };
    const say = vi.fn();
    expect(interrupt(A, actor("running"), say)).toBe(true);
    await vi.waitFor(() => expect(say).toHaveBeenCalledWith("Not interrupted: s is not at work: no turn to stop"));
    expect(chatOf(A).interrupting).toBeNull();
  });
});

describe("the message taken back", () => {
  it("is untouched while the stop key is the last typed, after the call before", () => {
    expect(
      [
        actor("running", { taken: TAKEN, stopped_at: 60.0 }),
        actor("running", { taken: TAKEN, stopped_at: null }),
        actor("running", { taken: TAKEN, stopped_at: 40.0 }),
        actor("running", { stopped_at: 60.0 }),
      ].map((a) => untouched(A, a)),
    ).toEqual([true, false, false, false]);
  });

  it("is put in the message box once, and not again once cleared, nor after a reload", () => {
    const there = actor("idle", { taken: TAKEN, stopped_at: 60.0 });
    expect(put(there)).toEqual(["and the columns?", "and the columns?"]);
    type("");
    expect(put(there)).toEqual(["", ""]); // cleared: not put back
    reload();
    expect(put(there)).toEqual(["", ""]); // nor after a reload
  });

  it("is taken out once sent or changed in the terminal", () => {
    const there = actor("idle", { taken: TAKEN, stopped_at: 60.0 }),
      gone = actor("idle");
    expect(put(there)).toEqual(["and the columns?", "and the columns?"]);
    expect(put(gone)).toEqual(["", ""]);
  });

  it("is left as it is once changed here, and not put over something written", () => {
    const there = actor("idle", { taken: TAKEN, stopped_at: 60.0 }),
      gone = actor("idle");
    put(there);
    type("and the rows?");
    expect(put(gone)).toEqual(["and the rows?", "and the rows?"]);
    sessionStorage.clear();
    keepDraft(A, "");
    type("my draft");
    expect(put(there)).toEqual(["my draft", "my draft"]);
  });

  it("is not put where it is not in the harness's box", () => {
    expect(put(actor("idle", { taken: TAKEN, stopped_at: null }))).toEqual(["", ""]);
  });
});
