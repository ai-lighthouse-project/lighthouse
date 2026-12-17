// The lines under a working turn kept a while (hold.ts): what they say the agent does stays at least half a second once
// shown, then what it does then shows -- a call run meanwhile said "Ran:" or "Failed:" there -- and the turn's end
// waits for it too; an Esc, a question and a stop show at once.
import { act } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { callRunOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { statusHold } from "./hold";
import type { CallRun, Current } from "./types";
import { AT, chatView, now, showEveryKind, testPage, turn } from "./testing";

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
  vi.setSystemTime((AT + 3600) * 1000);
  showEveryKind();
  statusHold.ms = 500;
});
afterEach(() => {
  statusHold.ms = 0;
  vi.useRealTimers();
  document.body.replaceChildren();
});

/** The latest turn (1) as the view has it: `state`, thinking, its latest call and how many it made. */
const at = ({
  state = "working",
  thinking = false,
  last = null,
  calls = 0,
}: {
  state?: Current["state"];
  thinking?: boolean;
  last?: CallRun | null;
  calls?: number;
}) => {
  const ts = [turn(0), turn(1, { replies: [], calls, last })];
  return { view: chatView(ts, { current: now(ts, state, thinking ? { doing: { kind: "thinking" } } : {}) }) };
};
const run = (text: string, running = true, error = false) => callRunOf(text, { id: text, running, error });
const later = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

describe("the lines under a working turn", () => {
  it("keep what they say at least half a second once shown, then say what the agent does then", () => {
    const { page } = testPage([turn(0)]);
    const node = page.draw(at({ thinking: true }));
    const said = () => node.querySelector("#fl-turn-1 .fl-working .now")!.textContent;
    const dot = () => node.querySelector("#fl-turn-1 .fl-working .now .dot")?.className;
    expect(said()).toBe("Thinking…");
    later(600);
    page.draw(at({ last: run("ls"), calls: 1 })); // (shown long enough: at once)
    expect(said()).toBe("Running:ls");
    later(90);
    page.draw(at({ last: run("ls", false), calls: 1 })); // run, working on
    expect(said()).toBe("●Ran:ls"); // (as it went: run)
    expect(dot()).toBe("dot ok");
    later(60);
    page.draw(at({ last: run("make"), calls: 2 })); // the next call, ls's time not up
    expect(said()).toBe("●Ran:ls");
    later(349);
    expect(said()).toBe("●Ran:ls");
    later(1);
    expect(said()).toBe("Running:make"); // what it does once ls's time is up
    later(100);
    page.draw(at({ last: run("make", false, true), calls: 2 }));
    expect(said()).toBe("●Failed:make");
    expect(dot()).toBe("dot err");
  });

  it("say a call run without how it went seen as run, no colour said", () => {
    const { page } = testPage([turn(0)]);
    const node = page.draw(at({ last: run("ls"), calls: 1 }));
    page.draw(at({ last: run("make"), calls: 2 })); // (ls's end not seen: the next call in the same view)
    expect(node.querySelector("#fl-turn-1 .fl-working .now")!.textContent).toBe("●Ran:ls");
    expect(node.querySelector("#fl-turn-1 .fl-working .now .dot")!.className).toBe("dot");
  });

  it("wait for the last one's time before the turn ends; an Esc, a question and a stop show at once", () => {
    const { page } = testPage([turn(0)]);
    const node = page.draw(at({ last: run("ls"), calls: 1 }));
    const working = () => node.querySelector("#fl-turn-1 .fl-working:not(.fl-finished)");
    later(100);
    page.draw(at({ state: "done", last: null, calls: 1 }));
    expect(working()).not.toBeNull();
    expect(page.frame!.querySelector(".fl-done")).toBeNull();
    later(400);
    expect(working()).toBeNull();
    expect(page.frame!.querySelector(".fl-done")).not.toBeNull();
    // the next turn at work at once, and what asks, stops or is the reader's own at once
    for (const then of [{ ...at({ state: "asking" }) }, { ...at({ state: "stopped" }) }]) {
      page.draw(at({ last: run("ls"), calls: 1 }));
      expect(working()).not.toBeNull();
      page.draw(then);
      expect(working()).toBeNull();
    }
    page.draw(at({ last: run("ls"), calls: 1 }));
    page.draw({ ...at({ thinking: true }), interrupting: true });
    expect(node.querySelector("#fl-turn-1 .fl-working .now")!.textContent).toBe("Interrupting…");
  });
});
