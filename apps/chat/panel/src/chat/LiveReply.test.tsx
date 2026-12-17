import { act } from "@testing-library/react";
import { loadVendored } from "@lighthouse/ui/testing";
import { beforeAll, describe, expect, it } from "vitest";
import { openingOf, replyOf } from "../core/api/testing";
import { takeLiveReply } from "./LiveReply";
import { setChatStyle, useChatStyle } from "./style";
import { AT, chatView, now, showEveryKind, testPage, turn } from "./testing";

beforeAll(() => loadVendored());

describe("live replies", () => {
  it("shows growing text under an acknowledged opening before the reply is saved", () => {
    showEveryKind();
    const opening = openingOf("Tell me a story", { began: AT, seen: true });
    const { page } = testPage([], { running: true, view: chatView([], { opening }) });
    const node = page.draw();
    const part = "answer:0";
    try {
      act(() => takeLiveReply(page.feed.key, { part, text: "Once" }));
      expect(node.querySelector(".fl-turn.opened .fl-live-reply")?.textContent).toContain("Once");

      act(() => takeLiveReply(page.feed.key, { part, text: "Once upon a time" }));
      expect(node.querySelector(".fl-turn.opened .fl-live-reply")?.textContent).toContain("Once upon a time");

      const saved = [turn(0, { replies: [{ ...replyOf({ kind: "text", text: "Once upon a time" }), preview: part }] })];
      page.draw({ view: chatView(saved, { current: now(saved, "working") }) });
      expect(node.querySelector(".fl-live-reply")).toBeNull();
      expect(node.querySelector(".fl-reply .md")?.textContent).toContain("Once upon a time");
    } finally {
      act(() => takeLiveReply(page.feed.key, null));
    }
  });

  const savedTerminalPresets = ["Claude Code–inspired", "Codex-inspired"];
  it.each(savedTerminalPresets)("keeps the live reply when %s selects Terminal view", (preset) => {
    showEveryKind();
    const turns = [turn(0, { end: null, replies: [] })];
    const current = now(turns, "working");
    const { page } = testPage(turns, { running: true, view: chatView(turns, { current }) });
    const node = page.draw();
    const part = "answer:0";
    try {
      act(() => takeLiveReply(page.feed.key, { part, text: "First" }));
      expect(node.querySelector(".fl-live-reply .md")?.textContent?.trim()).toBe("First");
      act(() => setChatStyle(preset));
      expect(page.draw()).toBe(node);
      expect(useChatStyle.getState().style.name).toBe("Terminal view");
      expect(node.querySelector(".fl-live-reply .md")?.textContent?.trim()).toBe("First");
      act(() => takeLiveReply(page.feed.key, { part, text: "First **second**" }));
      expect(node.querySelector(".fl-live-reply strong")?.textContent).toBe("second");

      const complete = [
        turn(0, { end: null, replies: [{ ...replyOf({ kind: "text", text: "First **second**" }), preview: part }] }),
      ];
      page.draw({ view: chatView(complete, { current }) });
      expect(node.querySelector(".fl-live-reply")).toBeNull();
      expect(node.querySelectorAll(".fl-reply strong")).toHaveLength(1);
      page.draw({ running: false, view: chatView(complete.map((t) => ({ ...t, end: AT + 5 }))) });
      expect(node.querySelector(".fl-finished .fl-times")?.textContent).toMatch(/^Worked for 5s · /);
    } finally {
      act(() => {
        takeLiveReply(page.feed.key, null);
        setChatStyle("Lighthouse");
      });
    }
  });
});
