// (1.11) An app's message as Chat draws it by the shape its kind declares (notice.ts's appMessageOf): the user's own words
// an app carried as theirs, its source line above them (Bubble.tsx's YoursWords); a note an app gave the agent as it
// worked, where it came (Reply.tsx's AppNote) -- a notice, an actor message's row, under the Notices switch -- and one its
// kind says the app draws in place (inline: Chat's own page error) not at all.
import { act } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { replyOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { useShown } from "./shown";
import { showEveryKind, testPage, turn } from "./testing";

beforeAll(() => loadVendored());
beforeEach(() => {
  localStorage.clear();
  showEveryKind();
});
afterEach(() => document.body.replaceChildren());

const app = (id: string, kind: string, fields: Record<string, unknown>, more = {}) => ({
  from: "app",
  id,
  name: null,
  kind,
  fields,
  by_user: false,
  text: "the words the agent was given",
  ...more,
});

describe("an app's message", () => {
  it("draws the user's words an app carried as theirs, its source line above them, linked", () => {
    const sender = app("notes", "line", { page: "Todo", page_id: "p1", words: "water the plants" }, { by_user: true });
    const node = testPage([turn(0, { text: "(From my Notes) water the plants", sender })]).page.draw();
    const head = node.querySelector("#fl-turn-0 .fl-head > .fl-user")!;
    expect(head.className).toBe("fl-user"); // (the user's own: no notice, no band)
    expect(head.parentElement!.className).toBe("fl-head"); // a turn of the user's: its head's, with its files button
    expect(head.parentElement!.querySelector(".fl-files-btn, .fl-btns")).not.toBeNull();
    expect(head.querySelector(".app-from")!.textContent).toBe("From Notes · Todo");
    expect(head.querySelector(".app-from a")!.getAttribute("href")).toBe("ag://notes/page/p1");
    expect(head.querySelector(".app-words")!.textContent).toBe("water the plants");
    expect(node.querySelector(".fl-crew")).toBeNull();
  });

  it("draws a note an app gave as the agent worked where it came, by its kind; an inline one not at all", () => {
    const note = (sender: unknown) => replyOf({ kind: "app_note", sender } as never);
    const ended = app("executor", "command_ended", { how: "Finished", command: "make", result: "exit 0" });
    const t = turn(0, {
      replies: [
        replyOf({ kind: "text", text: "Building." }),
        note(ended),
        note(app("chat", "page_error", { error: "ReferenceError" })),
        replyOf({ kind: "text", text: "Built." }),
      ],
    });
    const node = testPage([t]).page.draw();
    const notes = () => [...node.querySelectorAll<HTMLDetailsElement>("#fl-turn-0 .fl-reply.actor-msg.notice")];
    expect(notes()).toHaveLength(1); // (the page's error: Chat draws it under the page, never here)
    const [n] = notes();
    expect(n.querySelector("summary .dot")!.textContent).toBe("■"); // (the notices' square)
    expect(n.querySelector("summary .lbl")!.textContent).toBe("Notice:");
    expect(n.querySelector("summary .first")!.textContent).toBe("Finished: make · exit 0");
    expect(n.querySelector(".msg-route")!.textContent).toBe("From Executor to this agent");
    expect(n.querySelector(".said")!.textContent).toBe("the words the agent was given");
    expect(node.querySelector("#fl-turn-0")!.textContent).not.toContain("ReferenceError");
    act(() => useShown.getState().set("notices", false));
    expect(notes()).toHaveLength(0);
  });

  it("draws a note carrying the user's words as the user's own bubble, never a thought's or a notice's row", () => {
    const yours = app("notes", "line", { page: "Todo", page_id: "p1", words: "and the ferns" }, { by_user: true });
    const t = turn(0, {
      replies: [
        replyOf({ kind: "text", text: "Watering." }),
        replyOf({ kind: "app_note", sender: yours } as never),
        replyOf({ kind: "text", text: "Done." }),
      ],
    });
    const node = testPage([t]).page.draw();
    expect(node.querySelector("#fl-turn-0 .fl-reply.actor-msg")).toBeNull();
    const bubble = node.querySelector("#fl-turn-0 .fl-user:not(.fl-head > .fl-user)")!;
    expect(bubble.className).toBe("fl-user"); // (the user's own: its band and box)
    expect(bubble.querySelector(".app-from")!.textContent).toBe("From Notes · Todo");
    expect(bubble.querySelector(".app-words")!.textContent).toBe("and the ferns");
  });
});
