// (step 30) The actor's own list of what it plans to do, under the latest turn (Todos.tsx): at work, each item as its
// task tools left it, a long list folded round the item at work; its turn over, under one line that folds it, folded
// already once all done; a list with items left kept under the turns after the one that changed it, one all done not.
import { act } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { loadVendored } from "@lighthouse/ui/testing";
import { ACTOR, AT, chatView, now, testPage, turn } from "./testing";
import { leftIn, shownOf, TODOS_SHOWN, todosOf, type TodoItem } from "./Todos";
import type { Actor } from "./types";

beforeAll(() => loadVendored());
afterEach(() => document.body.replaceChildren());

const item = (id: string, text: string, status = "pending", activeForm: string | null = null): TodoItem => ({
  id,
  text,
  active_form: activeForm,
  status,
});
const LIST = [
  item("1", "Read the code", "completed"),
  item("2", "Write it", "in_progress", "Writing it"),
  item("3", "Test it"),
];

/** The page with two turns, the latest at work or done, the actor's list as `todos` changed at `todosAt`. */
function drawn(state: "working" | "done", todos: TodoItem[], todosAt: number) {
  const ts = [turn(0), turn(1)];
  const info = { ...ACTOR, todos, todos_at: todosAt } as Actor;
  const { page } = testPage(ts, { view: chatView(ts, { current: now(ts, state) }), info });
  return page.draw();
}

describe("Todos", () => {
  it("lists each item at work as its task tools left it: done, what it says as it does it, to do", () => {
    const node = drawn("working", LIST, AT + 70);
    const items = [...node.querySelectorAll("#fl-turn-1 .fl-todos .todo")];
    expect(items.map((i) => [i.className, i.textContent])).toEqual([
      ["todo completed", "\u2714Read the code"],
      ["todo in_progress", "\u25FCWriting it"],
      ["todo pending", "\u25FBTest it"],
    ]);
    expect(node.querySelector("#fl-turn-0 .fl-todos")).toBeNull(); // (the latest turn's alone)
  });

  it("its turn over with items left, shows it under one line that folds it", () => {
    const node = drawn("done", LIST, AT + 70);
    const line = node.querySelector<HTMLButtonElement>(".fl-todos .todos-line")!;
    expect(line.textContent).toBe("Tasks · 1 of 3 done");
    expect(line.getAttribute("aria-expanded")).toBe("true");
    expect(node.querySelectorAll(".fl-todos .todo").length).toBe(3);
    expect(node.querySelector(".fl-todos .todo.in_progress")!.textContent).toBe("◼Write it"); // (at work no more)
    act(() => line.click());
    expect(node.querySelector(".fl-todos .todo")).toBeNull();
    expect(node.querySelector(".fl-todos .todos-line")!.getAttribute("aria-expanded")).toBe("false");
  });

  it("its turn over with every item done, says it in one line that opens it", () => {
    const allDone = LIST.map((i) => ({ ...i, status: "completed" }));
    const node = drawn("done", allDone, AT + 70);
    const line = node.querySelector<HTMLButtonElement>(".fl-todos .todos-line")!;
    expect(line.textContent).toBe("Tasks · 3 of 3 done");
    expect(node.querySelector(".fl-todos .todo")).toBeNull();
    act(() => line.click());
    expect(node.querySelectorAll(".fl-todos .todo.completed").length).toBe(3);
  });

  it("keeps a list with items left under the turns after the one that changed it, as Claude Code's terminal does", () => {
    // changed in turn 0 (began AT), turn 1 now the latest: a new message does not take the list away
    const working = drawn("working", LIST, AT + 10);
    expect(working.querySelectorAll("#fl-turn-1 .fl-todos .todo").length).toBe(3);
    expect(working.querySelector("#fl-turn-0 .fl-todos")).toBeNull();
    expect(drawn("done", LIST, AT + 10).querySelectorAll("#fl-turn-1 .fl-todos .todo").length).toBe(3);
    expect(todosOf({ todos: LIST, todos_at: null } as unknown as Actor, AT)).toEqual(LIST);
  });

  it("shows none all done that the turn did not change, nor an empty list", () => {
    const allDone = LIST.map((i) => ({ ...i, status: "completed" }));
    expect(leftIn(allDone)).toBe(false);
    expect(drawn("working", allDone, AT + 10).querySelector(".fl-todos")).toBeNull(); // (its terminal cleared it)
    expect(drawn("done", allDone, AT + 10).querySelector(".fl-todos")).toBeNull();
    expect(drawn("working", [], AT + 70).querySelector(".fl-todos")).toBeNull();
    expect(todosOf({ todos: allDone, todos_at: null } as unknown as Actor, AT)).toBeNull();
  });

  it("folds a long list round the item at work, the rest a click away", () => {
    const long = Array.from({ length: 12 }, (_, n) =>
      item(String(n + 1), `Step ${n + 1}`, n < 7 ? "completed" : n === 7 ? "in_progress" : "pending"),
    );
    expect(shownOf(long)).toEqual({ from: 5, to: 5 + TODOS_SHOWN });
    const node = drawn("working", long, AT + 70);
    expect(node.querySelectorAll(".fl-todos .todo").length).toBe(TODOS_SHOWN);
    const more = node.querySelector<HTMLButtonElement>(".fl-todos .todos-more")!;
    expect(more.textContent).toBe("7 of 12 done \u00b7 show all 12");
    act(() => more.click());
    expect(node.querySelectorAll(".fl-todos .todo").length).toBe(12);
    act(() => node.querySelector<HTMLButtonElement>(".fl-todos .todos-more")!.click()); // "Show less"
    expect(node.querySelectorAll(".fl-todos .todo").length).toBe(TODOS_SHOWN);
    const over = drawn("done", long, AT + 70); // its turn over, folded the same under its line
    expect(over.querySelectorAll(".fl-todos .todo").length).toBe(TODOS_SHOWN);
    expect(over.querySelector(".fl-todos .todos-more")!.textContent).toBe("7 of 12 done · show all 12");
  });
});
