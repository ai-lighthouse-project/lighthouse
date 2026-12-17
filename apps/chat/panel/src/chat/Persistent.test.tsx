// What an agent said, by its type (laid.ts): every persistent message it gave whole where it came, its progress updates
// and steps between them folded -- all of them behind the turn's one +, at its end, but its latest few; a turn with none (no
// types given, a malformed marker: no `message_type`) its last message whole, as before. A turn folded -- an earlier
// one, every one under Collapse all -- folds them with it.
import { act, fireEvent } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { replyOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { LATEST_SHOWN, laid } from "./laid";
import { useShown } from "./shown";
import { foldsOf } from "./store";
import { AT, showEveryKind, testPage, turn } from "./testing";
import type { Step } from "./TurnFiles";

const NOW = AT + 3600;
const kept = (text: string) => replyOf({ kind: "text", text, message_type: "persistent_message" });
const update = (text: string) => replyOf({ kind: "text", text, message_type: "progress_update" });
const plain = (text: string) => replyOf({ kind: "text", text });
/** Each message shown whole in a turn, by its words; and those folded to a line among its steps. */
const wholeIn = (node: HTMLElement, n: number) =>
  [...node.querySelectorAll(`#fl-turn-${n} > .fl-eased > details.fl-reply.main`)].map((d) =>
    d.querySelector(".md")!.textContent!.trim(),
  );
const minorIn = (node: HTMLElement, n: number) =>
  [...node.querySelectorAll(`#fl-turn-${n} .fl-minor > details.fl-reply`)].map((d) => d.id);
/** A turn's rows in order: its + (or −) by its words, each message shown whole by its words, each step by its id. */
const laidIn = (node: HTMLElement, n: number) =>
  [...node.querySelectorAll<HTMLElement>(`#fl-turn-${n} .fl-more, #fl-turn-${n} details.fl-reply`)].map((x) =>
    x.matches(".fl-more") ? x.textContent! : x.matches(".main") ? x.querySelector(".md")!.textContent!.trim() : x.id,
  );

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

describe("a turn laid out by its messages' types", () => {
  const steps = (...replies: ReturnType<typeof replyOf>[]): Step[] => replies.map((r, i) => ({ r, i }));
  it("shows every persistent message whole, the steps since the one before it before it, the rest after", () => {
    const got = laid(steps(update("a"), kept("X"), update("b"), update("c"), kept("Y"), update("d")));
    expect(got.kept).toBe(true);
    expect(
      got.runs.map((r) => [r.minor.map((s) => ("r" in s ? s.r.text : "")), "r" in r.main! ? r.main.r.text : ""]),
    ).toEqual([
      [["a"], "X"],
      [["b", "c"], "Y"],
    ]);
    expect(got.after.map((s) => ("r" in s ? s.r.text : ""))).toEqual(["d"]);
    // the turn's end is after the last: no run keeps any shown outside its +
    expect(got.runs.map((r) => r.shown)).toEqual([0, 0]);
  });
  it("shows the last message whole where none is persistent and it gave no type: no types, a malformed marker", () => {
    for (const replies of [
      [plain("a"), plain("b")],
      [update("a"), plain("b")],
      [plain("[type=final] a"), plain("b")],
    ]) {
      const got = laid(steps(...replies));
      expect(got.kept).toBe(false);
      expect(got.runs.map((r) => r.minor.length)).toEqual([1]);
      expect("r" in got.runs[0].main! && got.runs[0].main.r.text).toBe("b");
      expect(got.after).toEqual([]);
    }
    expect(laid(steps(replyOf({ kind: "thinking", texts: ["hm"] }))).runs.map((r) => r.main)).toEqual([null]);
    expect(laid([])).toEqual({ runs: [], after: [], kept: false });
  });
  it("shows whole each message with no type an answer ended with, the turn going on after it; a typed one by its type", () => {
    const ended = (text: string) => replyOf({ kind: "text", text, ends_turn: true });
    const endedUpdate = (text: string) =>
      replyOf({ kind: "text", text, message_type: "progress_update", ends_turn: true });
    const got = laid(steps(plain("a"), ended("Reported."), plain("b"), endedUpdate("c"), plain("Done.")));
    expect(got.kept).toBe(false);
    expect(
      got.runs.map((r) => [r.minor.map((s) => ("r" in s ? s.r.text : "")), "r" in r.main! ? r.main.r.text : ""]),
    ).toEqual([
      [["a"], "Reported."],
      [["b", "c"], "Done."],
    ]);
    expect(got.after).toEqual([]);
    expect(got.runs.map((r) => r.shown)).toEqual([0, LATEST_SHOWN]);
  });
  it("shows a reply with no type whole after the persistent messages; a message before it with none folds", () => {
    const got = laid(steps(plain("a"), kept("X"), update("b"), plain("c"), plain("Done.")));
    expect(got.kept).toBe(true);
    expect(
      got.runs.map((r) => [r.minor.map((s) => ("r" in s ? s.r.text : "")), "r" in r.main! ? r.main.r.text : ""]),
    ).toEqual([
      [["a"], "X"],
      [["b", "c"], "Done."],
    ]);
    expect(got.after).toEqual([]);
    // the steps before the reply keep the latest few shown, at the turn's end; those before the persistent one none
    expect(got.runs.map((r) => r.shown)).toEqual([0, LATEST_SHOWN]);
  });
  it("keeps the type of a turn's last message where it gave one: a progress update last folds", () => {
    const got = laid(steps(kept("X"), update("b")));
    expect(got.runs.map((r) => ("r" in r.main! ? r.main.r.text : ""))).toEqual(["X"]);
    expect(got.after.map((s) => ("r" in s ? s.r.text : ""))).toEqual(["b"]);
    const alone = laid(steps(update("a"), update("b")));
    expect(alone.kept).toBe(false);
    expect(alone.runs.map((r) => [r.minor.length, r.main, r.shown])).toEqual([[2, null, LATEST_SHOWN]]);
  });
});

describe("Turns, by their messages' types", () => {
  it("draws each persistent message whole where it came, its progress updates folded between them", () => {
    const replies = [
      update("u0"),
      update("u1"),
      update("u2"),
      update("u3"),
      kept("Found it."),
      update("u5"),
      kept("Fixed."),
    ];
    const node = testPage([turn(0, { replies })]).page.draw();
    expect(wholeIn(node, 0)).toEqual(["Found it.", "Fixed."]);
    expect(
      [...node.querySelectorAll<HTMLDetailsElement>("#fl-turn-0 > .fl-eased > details.fl-reply.main")].map(
        (d) => d.open,
      ),
    ).toEqual([true, true]);
    // the four updates before the first behind a +, drawn where they came: before it; the one before the last shown
    expect(laidIn(node, 0)).toEqual(["+4 other messages", "Found it.", "fl-r-0-5", "Fixed."]);
    expect(minorIn(node, 0)).toEqual(["fl-r-0-5"]);
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    expect(minorIn(node, 0)).toEqual(["fl-r-0-0", "fl-r-0-1", "fl-r-0-2", "fl-r-0-3", "fl-r-0-5"]);
  });
  it("keeps the latest few shown at the turn's end alone: before its reply, or after its last persistent message", () => {
    // done: the steps before the reply, the latest two shown and the rest behind a +; those before "Found it." all
    const done = [
      update("u0"),
      kept("Found it."),
      update("u2"),
      update("u3"),
      update("u4"),
      update("u5"),
      plain("Done."),
    ];
    let node = testPage([turn(0, { replies: done })]).page.draw();
    expect(wholeIn(node, 0)).toEqual(["Found it.", "Done."]);
    // a + where each group of folded steps came, counting its own: the update before "Found it." before it
    expect(laidIn(node, 0)).toEqual([
      "+1 other message",
      "Found it.",
      "+2 other messages",
      "fl-r-0-4",
      "fl-r-0-5",
      "Done.",
    ]);
    // opened (one click, every + of the turn): each step where it came, a − where each + was
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    expect(laidIn(node, 0)).toEqual([
      "−1 other message",
      "fl-r-0-0",
      "Found it.",
      "−2 other messages",
      "fl-r-0-2",
      "fl-r-0-3",
      "fl-r-0-4",
      "fl-r-0-5",
      "Done.",
    ]);
    document.body.replaceChildren();
    // at work after "Found it.": its updates since, the latest two shown and the rest behind a +
    const working = [update("u0"), update("u1"), kept("Found it."), ...[3, 4, 5, 6].map((k) => update(`u${k}`))];
    node = testPage([turn(0, { replies: working })]).page.draw();
    expect(wholeIn(node, 0)).toEqual(["Found it."]);
    expect(laidIn(node, 0)).toEqual(["+2 other messages", "Found it.", "+2 other messages", "fl-r-0-5", "fl-r-0-6"]);
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    expect(minorIn(node, 0)).toEqual(["fl-r-0-0", "fl-r-0-1", "fl-r-0-3", "fl-r-0-4", "fl-r-0-5", "fl-r-0-6"]);
  });
  it("draws a + before each reply, where its steps came, in a turn going back and forth with another agent", () => {
    const ended = (text: string) => replyOf({ kind: "text", text, ends_turn: true });
    const coordinator = (text: string) =>
      replyOf({ kind: "received", sender: { from: "coordinator", id: null, name: null, text } });
    const replies = [
      plain("Reading."),
      ended("Asked the coordinator."),
      coordinator("Push it."),
      plain("Pushing."),
      ended("Pushed."),
      coordinator("Clean up."),
      plain("Cleaning up."),
      plain("Done."),
    ];
    const node = testPage([turn(0, { replies })]).page.draw();
    // the steps before each reply behind a + of their own, before it; the latest two, before the last, shown
    expect(laidIn(node, 0)).toEqual([
      "+1 other message",
      "Asked the coordinator.",
      "+2 other messages",
      "Pushed.",
      "fl-r-0-5",
      "fl-r-0-6",
      "Done.",
    ]);
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    expect(laidIn(node, 0)).toEqual([
      "−1 other message",
      "fl-r-0-0",
      "Asked the coordinator.",
      "−2 other messages",
      "fl-r-0-2",
      "fl-r-0-3",
      "Pushed.",
      "fl-r-0-5",
      "fl-r-0-6",
      "Done.",
    ]);
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    expect(node.querySelectorAll("#fl-turn-0 .fl-more")).toHaveLength(2);
    expect(minorIn(node, 0)).toEqual(["fl-r-0-5", "fl-r-0-6"]);
  });
  it("folds them with their turn: an earlier turn folded, and every turn under Collapse all, shows its message alone", () => {
    const { page } = testPage([
      turn(0, { replies: [update("working"), kept("The answer of 0.")] }),
      turn(1, { replies: [plain("Answer 1")] }),
      turn(2),
      turn(3, { replies: [update("checking"), kept("The answer of 3.")] }),
    ]);
    const node = page.draw();
    expect([0, 1].map((n) => node.querySelector(`#fl-turn-${n}`)!.className)).toEqual([
      "fl-turn folded",
      "fl-turn folded",
    ]);
    expect(node.querySelector("#fl-turn-0 .fl-reply")).toBeNull();
    expect(node.querySelector("#fl-turn-1 .fl-reply")).toBeNull();
    expect(wholeIn(node, 3)).toEqual(["The answer of 3."]); // (the latest, whole)
    act(() => foldsOf(page.feed.key).getState().collapseAll());
    expect(node.querySelector("#fl-turn-0 .fl-reply")).toBeNull();
    expect(wholeIn(node, 3)).toEqual(["The answer of 3."]); // (the latest is never folded)
  });

  it("shows only the types ticked in Messages' list, the box partly ticked while some are left out; kept so", () => {
    const { page } = testPage([turn(0, { replies: [update("Looking."), kept("Found it."), plain("Old words.")] })]);
    const node = page.draw();
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click()); // (the update before "Found it.")
    const bar = page.bar();
    const box = bar.querySelector<HTMLInputElement>("[data-shown=messages] .fl-show input")!;
    const caret = bar.querySelector<HTMLElement>("[data-shown=messages] .fl-caret")!;
    act(() => fireEvent.click(caret));
    const kinds = () => [...bar.querySelectorAll<HTMLInputElement>("[data-shown=messages] .fl-kinds-pop input")];
    expect([...bar.querySelectorAll("[data-shown=messages] .fl-kind")].map((n) => n.textContent)).toEqual([
      "Persistent messages",
      "Progress updates",
      "Untyped messages",
    ]);
    const said = () => [...node.querySelectorAll("#fl-turn-0 details.fl-reply .md")].map((d) => d.textContent!.trim());
    expect(said()).toEqual(["Looking.", "Found it.", "Old words."]);
    // the progress updates and the untyped left out: the persistent messages alone
    act(() => fireEvent.click(kinds()[1]));
    act(() => fireEvent.click(kinds()[2]));
    expect(said()).toEqual(["Found it."]);
    expect([box.checked, box.indeterminate]).toEqual([false, true]);
    expect(caret.title).toBe("Which messages: 1 of 3 kinds");
    expect(JSON.parse(localStorage.getItem("ag-platform-chat-msg-kinds-hidden")!).sort()).toEqual(
      ["progress_update", "untyped"].sort(),
    );
    // the progress updates alone
    act(() => fireEvent.click(kinds()[1]));
    act(() => fireEvent.click(kinds()[0]));
    expect(said()).toEqual(["Looking."]);
    // the box: every type again; and off, none -- one ticked then, it alone
    act(() => fireEvent.click(box));
    expect(said()).toEqual(["Looking.", "Found it.", "Old words."]);
    act(() => fireEvent.click(box));
    expect(useShown.getState().on.messages).toBe(false);
    expect(said()).toEqual([]);
    act(() => fireEvent.click(kinds()[0]));
    expect(said()).toEqual(["Found it."]);
    expect(useShown.getState().on.messages).toBe(true);
  });
});
