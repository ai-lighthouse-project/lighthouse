// What the actor's runtime took and never gave it, as the page says it (step 41: the view's `unsent`, Pending.tsx's
// Unsent): each message and what came of it, at the latest turn's end or, before any turn, under the actor's hello.
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { loadVendored } from "@galaxia/ui/testing";
import { currentOf, openingOf } from "../core/api/testing";
import { AT, chatView, showEveryKind, testPage, turn } from "./testing";

const NOW = AT + 3600;
const turns = (n: number) => Array.from({ length: n }, (_, i) => turn(i));

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW * 1000);
  showEveryKind();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("Unsent", () => {
  it("says the messages its runtime took and never gave it, and why, at the latest turn's end (step 41)", () => {
    const ts = turns(1);
    const unsent = [
      { cid: "p7", text: "lost one", at: NOW - 30, why: "not sent: its terminal ended" },
      { cid: "p8", text: "and this", at: NOW - 20, why: "not sent: its terminal ended" },
    ];
    const { page } = testPage(ts, { view: chatView(ts, { unsent }), mine: [{ cid: "p8", text: "and this", at: 0 }] });
    const node = page.draw();
    const told = node.querySelector("#fl-turn-0 > .fl-unsent")!;
    expect([...told.querySelectorAll(".fl-user .tx")].map((t) => t.textContent)).toEqual(["lost one", "and this"]);
    expect(told.querySelector(".lbl")!.textContent).toBe(
      "Not sent: its terminal ended. Send them again if you still want them.",
    );
    expect(node.querySelector(".fl-pending:not(.fl-unsent)")).toBeNull(); // the page's own send: the view has it
  });

  it("says a first message that may not have been given, before any turn, under the agent's hello", () => {
    const lost = "the agent service stopped while it was being sent; it may not have reached the agent";
    const unsent = [{ cid: "p1", text: "first ask", at: NOW - 30, why: lost }];
    const { page } = testPage([], { view: chatView([], { unsent }) });
    const node = page.draw();
    const told = node.querySelector(".fl-unsent")!;
    expect(told.querySelector(".fl-user .tx")!.textContent).toBe("first ask");
    expect(told.querySelector(".lbl")!.textContent).toBe(
      "The agent service stopped while it was being sent; it may not have reached the agent. Send it again if you still want it.",
    );
  });

  it("says what a message held for the actor waits for, in place of 'not received', and nothing once it is gone", () => {
    const ts = turns(1);
    const opening = openingOf("And now?", { cid: "p1", began: NOW - 20, unseen: true });
    const view = { opening, current: currentOf({ state: "opening", turn: "opening" }) } as const;
    const waits = "waiting for its tools: Lighthouse's tools";
    const { page } = testPage(ts, { view: chatView(ts, { ...view, waiting_for: waits }) });
    const opened = page.draw().querySelector(".fl-turn.opened")!;
    expect(opened.querySelector(".fl-tools-wait .lbl")!.textContent).toBe(
      "Not sent yet: waiting for its tools: Lighthouse's tools. It is sent once they are ready, and returned as not sent if they do not come.",
    );
    expect(opened.textContent).not.toContain("Not received by the session yet");
    const plain = testPage(ts, { view: chatView(ts, view) }).page.draw();
    expect(plain.querySelector(".fl-tools-wait")).toBeNull();
    expect(plain.querySelector(".fl-turn.opened")!.textContent).toContain("Not received by the session yet");
  });

  it("says a run started offline has no Lighthouse tools: after a turn, before any, and not once another run has them", () => {
    const ts = turns(1);
    const said =
      "Started offline: this run has no Lighthouse tools, only the agent's own. Close and reopen it once the server is back to get them.";
    const after = testPage(ts, { view: chatView(ts, { native_only: true }) }).page.draw();
    expect(after.querySelector("#fl-turn-0 > .fl-native-only .lbl")!.textContent).toBe(said);
    expect(after.querySelector(".fl-unsent")).toBeNull();
    const before = testPage([], { view: chatView([], { native_only: true }) }).page.draw();
    expect(before.querySelector(".fl-native-only .lbl")!.textContent).toBe(said);
    for (const over of [{}, { native_only: false }]) {
      expect(
        testPage(ts, { view: chatView(ts, over) })
          .page.draw()
          .querySelector(".fl-native-only"),
      ).toBeNull();
      expect(
        testPage([], { view: chatView([], over) })
          .page.draw()
          .querySelector(".fl-native-only"),
      ).toBeNull();
    }
  });
});
