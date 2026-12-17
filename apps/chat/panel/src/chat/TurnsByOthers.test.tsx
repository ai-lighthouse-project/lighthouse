// A message not the user's -- another actor's, a coordinator agent's, an app's notice, a watch's news -- as the page draws
// it: a row among the latest turn's replies (Reply.tsx's RECEIVED), written as the turn ran or starting the agent working
// again after it, folded behind its + with the rest; the session's first message alone, with no turn before it, a turn
// drawn as the user's -- its message in a bubble with who it is from, folded as the user's, a click on it showing it
// (Turn.tsx, Bubble.tsx's OtherWords).
import { act } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { actorOf, currentOf, gathererOf, homeOf, openingOf, replyOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { ACTOR, AT, chatView, showEveryKind, testPage, turn } from "./testing";
import type { Actor } from "./types";

const NOW = AT + 3600;
const HELPER: Actor = actorOf("abc12345-6789", { avatar: "animal/owl", name: { text: "Fixer", by: "user" } });
const turns = (n: number) => Array.from({ length: n }, (_, i) => turn(i));
const home = () => homeOf({ now: AT, gatherers: [gathererOf("g", { agents: [ACTOR, HELPER] })] });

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

const by = (from: "actor" | "coordinator", text: string, id: string | null = null) => ({
  sender: { from, id, name: null, text },
  text,
});

describe("an agent's first message, not the user's", () => {
  it("draws the first message another agent or a coordinator agent sent as the user's: a bubble with its sender's avatar and name, its files button, folded as the user's and shown by a click", () => {
    for (const [first, name, words] of [
      [by("actor", "Fix the parser.", "abc12345-6789"), "Fixer", "Fix the parser."],
      [by("coordinator", "Rebase onto main."), "Coordinator agent", "Rebase onto main."],
    ] as const) {
      const ts = turns(4);
      ts[0] = turn(0, first);
      const { page } = testPage(ts, { home: home() });
      const node = page.draw();
      // before the latest two answered: folded to its message, as the user's turns are
      expect(node.querySelector("#fl-turn-0")!.className).toBe("fl-turn folded");
      const head = node.querySelector("#fl-turn-0 > .fl-head")!;
      expect(head.className).toBe("fl-head by-other");
      const bubble = head.querySelector<HTMLElement>(":scope > .fl-user")!;
      expect(bubble.className).toBe("fl-user other agent");
      expect(bubble.querySelector(".other-from")!.textContent).toBe(name);
      expect(bubble.querySelector(".other-words")!.textContent).toBe(words);
      expect(bubble.textContent).not.toContain("started a turn");
      expect(bubble.querySelector("details.actor-msg")).toBeNull(); // (no row: the turn's own message)
      expect(head.querySelector(".fl-files-btn")).not.toBeNull();
      // its sender's avatar beside it (Bubble.tsx's FaceDot): Fixer's owl; no picture of the coordinator here, its dot
      if (name === "Fixer") expect(bubble.querySelector(".dot.face img")!.getAttribute("src")).toContain("owl");
      else expect(bubble.querySelector(".dot")!.textContent).toBe("●");
      // a click shows it whole
      expect([bubble.getAttribute("role"), bubble.getAttribute("aria-expanded")]).toEqual(["button", "false"]);
      expect(node.querySelector("#fl-turn-0 .fl-reply")).toBeNull();
      act(() => bubble.click());
      expect(node.querySelector("#fl-turn-0")!.className).toBe("fl-turn shown");
      expect(node.querySelector("#fl-m-0-0 .md")!.textContent!.trim()).toBe("Answer 0");
      // the user's turns after it: theirs, unbordered
      expect(node.querySelectorAll(".fl-user.other")).toHaveLength(1);
      document.body.replaceChildren();
    }
  });

  it("draws a first message an app's notice (Settings' Diagnose) or a watch's news gave as the user's too: a bubble with the notices' mark, who it is from, its files button, folded and shown by a click", () => {
    for (const [first, from] of [
      [
        {
          text: "Diagnose why machine gcp-1 is down.",
          sender: {
            from: "app",
            id: "settings",
            name: null,
            kind: "diagnose",
            by_user: false,
            fields: { machine: "gcp-1" },
            text: "Diagnose why machine gcp-1 is down.",
          },
        },
        "Settings · Diagnose gcp-1",
      ],
      [
        {
          text: "Update (watch 3): actor abc is done: its turn is over.",
          sender: { from: "update", id: "abc", name: null, how: "its turn is over", watch: 3, text: "" },
        },
        "Lighthouse (watch 3) · Agent abc is done · its turn is over",
      ],
    ] as const) {
      const ts = turns(4);
      ts[0] = turn(0, first);
      const { page } = testPage(ts);
      const node = page.draw();
      const t = node.querySelector("#fl-turn-0")!;
      expect(t.className).toBe("fl-turn folded"); // before the latest two answered: folded, as the user's are
      const head = t.querySelector(":scope > .fl-head")!;
      expect(head.className).toBe("fl-head by-other");
      const message = head.querySelector<HTMLElement>(":scope > .fl-user")!;
      expect([message.tagName, message.getAttribute("role"), message.className]).toEqual([
        "DIV",
        "button",
        "fl-user other notice",
      ]);
      expect(message.querySelector(".other-from")!.textContent).toBe(from);
      expect(message.textContent).not.toContain("started a turn");
      expect(message.querySelector("details")).toBeNull(); // (no row: the turn's own message)
      expect(head.querySelector(".fl-files-btn")).not.toBeNull();
      act(() => message.click());
      expect(t.className).toBe("fl-turn shown");
      expect(t.querySelector("#fl-m-0-0 .md")!.textContent!.trim()).toBe("Answer 0"); // its reply shown
      document.body.replaceChildren();
    }
  });
});

describe("a message not the user's that started the agent working again", () => {
  it("draws it as a row of the user's turn, as any message not the user's: no bubble of its own, no turn of its own, the turn's files button on the user's message", () => {
    const text = (s: string) => replyOf({ kind: "text", text: s });
    const coordinator = { from: "coordinator", id: null, name: null, text: "Also fix its tests." };
    const { page } = testPage(
      [
        turn(0, {
          text: "Fix the parser.",
          replies: [
            text("Fixed."),
            replyOf({ kind: "received", sender: coordinator, anew: true }),
            text("Tests fixed too."),
          ],
        }),
      ],
      { home: home() },
    );
    const node = page.draw();
    expect(node.querySelectorAll(".fl-turn")).toHaveLength(1);
    expect(node.querySelectorAll(".fl-head")).toHaveLength(1);
    expect(node.querySelector(".fl-user.other")).toBeNull();
    expect(node.textContent).not.toContain("started a turn");
    const head = node.querySelector("#fl-turn-0 > .fl-head")!;
    expect([head.className, head.querySelector(".fl-user .tx")!.textContent]).toEqual(["fl-head", "Fix the parser."]);
    expect(head.querySelector(".fl-files-btn")).not.toBeNull();
    const row = node.querySelector<HTMLDetailsElement>("#fl-r-0-1")!;
    expect(row.className).toBe("fl-reply actor-msg");
    expect(row.querySelector("summary .lbl")!.textContent).toBe("Agent message:");
    expect(row.querySelector("summary .first")!.textContent).toBe("Also fix its tests.");
    expect(node.querySelector("#fl-m-0-2 .md")!.textContent!.trim()).toBe("Tests fixed too.");
  });
});

describe("a message given as a turn ran", () => {
  it("draws another agent's message, an app's notice or a watch's news given as the turn ran as a row of it, where it came, folded behind its + with the rest", () => {
    const text = (s: string) => replyOf({ kind: "text", text: s });
    const coordinator = { from: "coordinator", id: null, name: null, text: "Also check b.py.\nThen report." };
    const app = {
      from: "app",
      id: "executor",
      name: null,
      kind: "command_ended",
      fields: {},
      text: "Background command ended.",
    };
    const news = { from: "update", id: "abc12345-6789", name: null, how: "its turn is over", watch: 3, text: "" };
    const { page } = testPage(
      [
        turn(0, {
          replies: [
            text("Reading a.py."),
            replyOf({ kind: "received", sender: coordinator }),
            text("Reading b.py."),
            replyOf({ kind: "received", sender: app }),
            replyOf({ kind: "received", sender: news }),
            text("Both read."),
          ],
        }),
      ],
      { home: home() },
    );
    const node = page.draw();
    // one turn: no turn of its own for any of them
    expect(node.querySelectorAll(".fl-turn")).toHaveLength(1);
    // the steps before the last message, 5: the first 3 behind the +, the latest 2 shown
    const more = node.querySelector<HTMLElement>("#fl-turn-0 .fl-more")!;
    expect(more.textContent).toBe("+3 other messages");
    expect(node.querySelector("#fl-r-0-1")).toBeNull();
    expect(node.querySelector("#fl-r-0-3.actor-msg.notice summary .lbl")!.textContent).toBe("Notice:");
    expect(node.querySelector("#fl-r-0-4.actor-msg.notice summary .first")!.textContent).toBe(
      "Fixer is done · its turn is over",
    );
    act(() => more.click());
    const row = node.querySelector<HTMLDetailsElement>("#fl-r-0-1")!;
    expect(row.className).toBe("fl-reply actor-msg");
    expect(row.querySelector("summary .lbl")!.textContent).toBe("Agent message:");
    expect(row.querySelector("summary .first")!.textContent).toBe("Also check b.py.");
    expect(row.querySelector(".msg-route")!.textContent).toBe("From Coordinator agent to this agent");
    // in the order they came, among the agent's own
    expect([...node.querySelectorAll("#fl-turn-0 .fl-minor > details")].map((d) => d.id)).toEqual([
      "fl-r-0-0",
      "fl-r-0-1",
      "fl-r-0-2",
      "fl-r-0-3",
      "fl-r-0-4",
    ]);
  });
});

describe("a message not the user's that opens a turn not stored yet", () => {
  it("is drawn from the start as the row it is stored as, after a turn: no bubble first; the session's first, in a bubble", () => {
    const coordinator = { from: "coordinator" as const, id: null, name: null, text: "Also fix its tests." };
    const opening = openingOf("Also fix its tests.", { began: NOW - 5, seen: true, sender: coordinator });
    const current = currentOf({ state: "opening", turn: "opening" });
    const ts = [turn(0, { text: "Fix the parser.", replies: [replyOf({ kind: "text", text: "Fixed." })] })];
    const { page } = testPage(ts, { home: home(), view: chatView(ts, { opening, current }) });
    const opened = page.draw().querySelector(".fl-turn.opened")!;
    expect(opened.className).toBe("fl-turn opened as-row");
    expect(opened.querySelector(".fl-head, .fl-user")).toBeNull(); // no bubble
    expect(opened.querySelector("summary .first")!.textContent).toBe("Also fix its tests."); // its row's line
    expect(opened.querySelector(".fl-working .now")!.textContent).toBe("Working…");
    // with no turn before it, it starts one: in a bubble, as it is stored
    const first = testPage([], { home: home(), view: chatView([], { opening, current }) }).page.draw();
    expect(first.querySelector(".fl-turn.opened")!.className).toBe("fl-turn opened");
    expect(first.querySelector(".fl-turn.opened .fl-head .fl-user.other")).not.toBeNull();
  });
});
