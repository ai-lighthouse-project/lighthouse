// How a turn stopped short, in its harness's own words (harness_kit's `stopped_says`, in @lighthouse/ui's harness-info.json, which
// test_platform_esc.py checks are harness_kit's): each harness's, and plain ones for a harness that says none its own.
// The cases test_platform_esc.py ran on the old page's stoppedLine.
import { act } from "@testing-library/react";
import { HARNESS_INFO as INFO, loadVendored } from "@lighthouse/ui/testing";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { actorOf, homeOf } from "../core/api/testing";
import type { HarnessInfo, Home } from "../core/api/types";
import type { Actor, Stopped } from "./types";
import { useChatData } from "./data";
import { stoppedLine } from "./Working";
import { ACTOR, AT, chatView, now, showEveryKind, testPage, turn } from "./testing";

const HARNESS_INFO = INFO as Record<string, HarnessInfo>;
const HOME: Home = homeOf({ harness_info: HARNESS_INFO, harness_default: "claude" });

const line = (info: Partial<Actor>, stopped: Stopped | null, latest: boolean) => {
  const got = stoppedLine(HOME, actorOf("c", info), { stopped }, latest);
  return got && [got.cls, `${got.lead} ${got.said}`];
};

describe("stoppedLine", () => {
  it("says it in each harness's words", () => {
    const claude = { harness: "claude", status: "idle" },
      codex = { harness: "codex", status: "idle" };
    const interrupted = { kind: "interrupted" },
      error = { kind: "error", text: "stream disconnected", status: null };
    expect([
      line(claude, interrupted, false),
      line(codex, interrupted, false),
      line(codex, { ...interrupted, reason: "budget_limited" }, false),
      line(codex, error, false),
      line(claude, { kind: "error", text: null, status: 529 }, false),
      line({ ...claude, status: "error" }, error, true), // the actor's error note says it
      line(claude, null, true),
      line({ harness: null, status: "idle" }, interrupted, false), // from before it was recorded
      line({ harness: "antigravity", status: "idle" }, interrupted, false),
    ]).toEqual([
      ["fl-stopped", "⎿ Interrupted · What should Claude do instead?"],
      ["fl-stopped", "■ Conversation interrupted"],
      ["fl-stopped error", "■ Goal budget reached - the turn was stopped."],
      ["fl-stopped error", "■ stream disconnected"],
      ["fl-stopped error", "⎿ API Error: 529"],
      null,
      null,
      ["fl-stopped", "⎿ Interrupted · What should Claude do instead?"],
      ["fl-stopped", "⎿ Interrupted"],
    ]);
  });

  it("says plain words with no home, or a harness it does not know", () => {
    expect(stoppedLine(null, actorOf("c", { harness: "x" }), { stopped: { kind: "error" } }, false)).toEqual({
      cls: "fl-stopped error",
      lead: "⎿",
      said: "Error",
    });
    expect(line({ harness: "nope" }, { kind: "interrupted", reason: "budget_limited" }, false)).toEqual([
      "fl-stopped",
      "⎿ Interrupted",
    ]);
  });
});

describe("Working", () => {
  const NOW = AT + 3600;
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

  it("updates the interruption label when harness metadata arrives after the conversation", () => {
    const { page } = testPage([turn(0, { stopped: { kind: "interrupted" } })], {
      home: null,
      info: { ...ACTOR, harness: "codex" },
    });
    const original = useChatData.getState();
    const node = page.draw();
    const label = () => node.querySelector(".fl-stopped")?.textContent;
    try {
      expect(label()).toBe("⎿Interrupted");
      act(() => useChatData.setState({ harnesses: HOME, harnessesSeq: original.harnessesSeq + 1 }));
      expect(label()).toBe("■Conversation interrupted");
      act(() => useChatData.setState({ harnesses: null, harnessesSeq: original.harnessesSeq + 2 }));
      expect(label()).toBe("⎿Interrupted");
    } finally {
      act(() => useChatData.setState({ harnesses: original.harnesses, harnessesSeq: original.harnessesSeq }));
    }
  });

  it("clears the interruption label's harness wording even when the pane still has old facts", () => {
    const { page } = testPage([turn(0, { stopped: { kind: "interrupted" } })], {
      home: HOME,
      info: { ...ACTOR, harness: "codex" },
    });
    const original = useChatData.getState();
    const node = page.draw();
    const label = () => node.querySelector(".fl-stopped")?.textContent;
    try {
      expect(label()).toBe("■Conversation interrupted");
      act(() => useChatData.setState({ harnesses: null, harnessesSeq: original.harnessesSeq + 1 }));
      expect(label()).toBe("⎿Interrupted");
      expect(page.draw().querySelector(".fl-stopped")?.textContent).toBe("⎿Interrupted");
    } finally {
      act(() => useChatData.setState({ harnesses: original.harnesses, harnessesSeq: original.harnessesSeq }));
    }
  });

  it("does not keep an interruption label after switching agents or clearing the current record", () => {
    const turns = [turn(0, { stopped: { kind: "interrupted" } })];
    const first = testPage(turns, { home: HOME, info: { ...ACTOR, harness: "codex" } }).page;
    const second = testPage(turns, { home: HOME, info: { ...ACTOR, harness: "claude" } }).page;
    const original = useChatData.getState().records;
    const list = useChatData.getState().list;
    const label = (node: HTMLElement) => node.querySelector(".fl-stopped")?.textContent;
    try {
      expect(label(first.draw())).toBe("■Conversation interrupted");
      act(() => list(first.feed.key, first.feed.info));
      const next = second.draw();
      expect(label(next)).toBe("⎿Interrupted · What should Claude do instead?");
      act(() => list(second.feed.key, { ...second.feed.info, harness: "codex" }));
      expect(label(next)).toBe("■Conversation interrupted");
      second.draw({ info: { ...second.feed.info, harness: "codex" } });
      act(() => list(second.feed.key, null));
      expect(label(next)).toBe("⎿Interrupted");
    } finally {
      act(() => useChatData.setState({ records: original }));
    }
  });

  it("shows activity only after the running turn has an observed timestamp", () => {
    const began = NOW - 30;
    const ts = [turn(0), turn(1, { at: began, began })];
    const current = now(ts, "working");
    const { page } = testPage(ts, {
      view: chatView(ts, { current }),
      info: { ...ACTOR, last: began - 1 },
      canInterrupt: true,
    });
    const node = page.draw();
    const times = () => node.querySelector("#fl-turn-1 .fl-times")!.textContent;
    expect(times()).toBe("30s so far · esc to interrupt");
    expect(node.querySelector("#fl-turn-1 .fl-working .now")!.textContent).toBe("Working…");
    expect(node.querySelector("#fl-turn-1 .fl-times [data-ago]")).toBeNull();

    page.draw({ info: { ...page.feed.info, last: began } });
    expect(times()).toBe("30s so far · esc to interrupt");
    page.draw({ info: { ...page.feed.info, last: null } });
    expect(times()).toBe("30s so far · esc to interrupt");

    page.draw({ info: { ...page.feed.info, last: NOW - 3 } });
    expect(times()).toBe("last activity 3s ago · 30s so far · esc to interrupt");
    page.draw({ view: { ...page.feed.view!, reading: { from: 0, done: 1, total: 2 } } });
    expect(times()).toBe("last activity 3s ago · 30s so far · esc to interrupt");
  });
});
