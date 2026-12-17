// The turn's latest call as the agent works: said on the lines under the turn ("Running:" and the call), where they say
// it works -- not a row of its own above them, taken away and drawn again at every call, the conversation moved by a
// line as it follows its end; among the commands where they show, its row comes in once it has run. Once the turn no
// longer works, its latest call under its messages: waiting on the user, or stopped on it (Reply.tsx's LastCall).
import { act, fireEvent } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { callRunOf, commandOf, replyOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { useShown } from "./shown";
import { AT, chatView, now, showEveryKind, testPage, turn } from "./testing";

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime((AT + 3600) * 1000);
  showEveryKind();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("the latest call", () => {
  it("says the call it runs on the lines under the turn, in place as it thinks and calls again: no row above them", () => {
    const thought = (...texts: string[]) => replyOf({ kind: "thinking", texts });
    const at = (over: Parameters<typeof turn>[1], state: "working" | "done" | "asking" = "working") => {
      const ts = [turn(0), turn(1, { replies: [thought("Read it.")], calls: 1, ...over })];
      return { view: chatView(ts, { current: now(ts, state) }) };
    };
    const { page } = testPage([turn(0)]);
    const rows = (node: HTMLElement) => node.querySelectorAll("#fl-turn-1 details.fl-reply.call");
    const line = (node: HTMLElement) => node.querySelector("#fl-turn-1 .fl-working")!;
    const said = (node: HTMLElement) => line(node).querySelector(".now")!.textContent;
    const node = page.draw(at({ last: callRunOf("cat a.py", { id: "c1", running: true }) }));
    expect(said(node)).toBe("Running:cat a.py");
    expect(rows(node)).toHaveLength(0);
    const drawn = line(node);
    // its thinking follows it (the view's `last` gone): the same lines, saying it works
    page.draw(at({ replies: [thought("Read it.", "It reads the box once.")] }));
    expect(said(node)).not.toMatch(/^Running:/);
    expect(line(node)).toBe(drawn);
    expect(rows(node)).toHaveLength(0);
    // its next call: said in the same place
    page.draw(
      at({
        replies: [thought("Read it.", "Now grep.")],
        calls: 2,
        last: callRunOf("grep box", { id: "c2", running: true }),
      }),
    );
    expect(said(node)).toBe("Running:grep box");
    expect(line(node)).toBe(drawn);
    expect(rows(node)).toHaveLength(0);
    // once it no longer works: no lines saying it does; its call under its messages where it waits on the user
    page.draw(at({ calls: 2, last: callRunOf("grep box", { id: "c2", running: true }) }, "asking"));
    expect(node.querySelector("#fl-turn-1 .fl-working")).toBeNull();
    expect(node.querySelector("#fl-turn-1 #fl-c-1-c2 summary")!.textContent).toBe("●Waiting for you:grep box");
  });

  it("says how the latest call is: running (on the lines under the turn), waiting for the user, stopped, or ran", () => {
    const draw = (state: "working" | "asking" | "done", running: boolean) => {
      const ts = [turn(0, { replies: [], last: callRunOf("sleep 9", { id: "x", running }) })];
      const { page } = testPage(ts, { view: chatView(ts, { current: now(ts, state) }) });
      return page.draw();
    };
    const words = (state: "working" | "asking" | "done", running: boolean) =>
      draw(state, running).querySelector("#fl-c-0-x summary .lbl")!.textContent;
    // at work: said where it says it works, "Running:" and the call -- no row of its own above that
    const working = draw("working", true);
    expect(working.querySelector("#fl-c-0-x")).toBeNull();
    expect(working.querySelector("#fl-turn-0 .fl-working .now")!.textContent).toBe("Running:sleep 9");
    expect(working.querySelector("#fl-turn-0 .fl-working [role=status]")!.textContent).toBe("Running:");
    expect(words("asking", true)).toBe("Waiting for you:");
    expect(words("done", true)).toBe("Stopped:");
    expect(words("done", false)).toBe("Ran:");
  });

  it("opens the call it runs from the lines under the turn, kept open once run and as the next comes, until folded", () => {
    const thought = (...texts: string[]) => replyOf({ kind: "thinking", texts });
    const shell = (command: string) => ({ name: "Bash", input: { command }, view: { shape: "shell", command } });
    const make = (output: string, running: boolean) =>
      callRunOf("make test", { id: "m", call: shell("make test"), running, output });
    const at = (over: Parameters<typeof turn>[1]) => {
      const ts = [turn(0), turn(1, { replies: [thought("Testing.")], calls: 1, ...over })];
      return { view: chatView(ts, { current: now(ts, "working") }) };
    };
    const { page } = testPage([turn(0)]);
    const node = page.draw(at({ last: make("3 passed", true) }));
    const line = () => node.querySelector("#fl-turn-1 .fl-working")!;
    const opened = () => line().querySelector(".fl-call-open");
    const button = line().querySelector<HTMLButtonElement>(".now > button.doing")!;
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(opened()).toBeNull();
    act(() => fireEvent.click(button));
    // its call and what it has printed so far, under the lines, no "Ran:" over it while it runs
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(opened()!.querySelector(".cv-src")!.textContent).toContain("make test");
    expect(opened()!.querySelector("pre.out")!.textContent).toBe("3 passed");
    expect(opened()!.querySelector(".ran")).toBeNull();
    page.draw(at({ last: make("3 passed\n5 passed", true) }));
    expect(opened()!.querySelector("pre.out")!.textContent).toBe("3 passed\n5 passed");
    // run, the agent thinking after it: still open, "Ran:" and its words over it
    page.draw(at({ replies: [thought("Testing.", "All pass.")] }));
    expect(line().querySelector(".now")!.textContent).not.toMatch(/^Running:/);
    expect(opened()!.querySelector(".ran")!.textContent).toBe("●Ran:make test");
    // its next call: that one said on the line, this one still open under it
    page.draw(
      at({ replies: [thought("Testing.", "All pass.")], calls: 2, last: callRunOf("ls", { id: "l", running: true }) }),
    );
    expect(line().querySelector(".now")!.textContent).toBe("Running:ls");
    expect(opened()!.querySelector(".ran")!.textContent).toBe("●Ran:make test");
    // folded by a click on it
    act(() => fireEvent.click(opened()!.querySelector(".ran")!));
    expect(opened()).toBeNull();
  });

  it("holds the call it runs out of the commands shown while it runs, said under the turn; its row comes in once run", () => {
    useShown.setState({ on: { ...useShown.getState().on, commands: true }, hiddenCmds: new Set() });
    const ls = commandOf("ls", { call: { view: { shape: "shell", command: "ls" } } }),
      make = commandOf("make", { call: { view: { shape: "shell", command: "make" } }, running: true });
    const at = (commands: (typeof ls)[], running = true) => {
      const ts = [
        turn(0),
        turn(1, { replies: [], calls: 2, last: callRunOf("make", { id: "m", call: make.call, running }) }),
      ];
      return {
        view: chatView(ts, { current: now(ts, "working") }),
        data: { turns: ts, turn: 1, files: [], commands, home: "/home/u" },
        running: true, // (the actor runs: its commands under way drawn running)
      };
    };
    const { page } = testPage([turn(0)]);
    const node = page.draw(at([ls])); // (fetched before its latest call)
    const steps = () => [...node.querySelectorAll("#fl-turn-1 details.fl-reply.call")].map((n) => n.id);
    expect(steps()).toEqual(["fl-cmd-1-0"]);
    expect(node.querySelector("#fl-turn-1 .fl-working .now")!.textContent).toBe("Running:make");
    page.draw(at([ls, make])); // (fetched again with it, running)
    expect(steps()).toEqual(["fl-cmd-1-0"]);
    // run: its row among them, the lines under the turn saying it works
    page.draw(at([ls, { ...make, running: false }], false));
    expect(steps()).toEqual(["fl-cmd-1-0", "fl-cmd-1-1"]);
    expect(node.querySelector("#fl-cmd-1-1 summary .lbl")!.textContent).toBe("Ran:");
    expect(node.querySelector("#fl-turn-1 .fl-working .now")!.textContent).toBe("Working…");
  });
});
