// The Monitor in React, drawn from its view-model with a host standing in for the panel (the page's own test of it,
// carried with it): a column for each group with actors, a card for each, a card drawn again only when what it shows
// changed -- an actor at work's stage kept as it was -- and in place once its turn is read.
import { fireEvent } from "@testing-library/react";
import { flushSync } from "react-dom";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildMonitor } from "./model";
import { Monitor, type MonitorHost } from "./Monitor";
import { actor, ctxOf, gatherer, homeOf } from "./testing";
import type { MonData } from "./types";

let box: HTMLElement;
let root: Root;
afterEach(() => {
  root.unmount();
  box.remove();
});
const boxOf = () => {
  box = document.createElement("div");
  document.body.append(box);
  root = createRoot(box);
  return box;
};
const draw = (m: ReturnType<typeof buildMonitor>, host: MonitorHost) =>
  flushSync(() => root.render(<Monitor m={m} host={host} />));

describe("the monitor", () => {
  const a1 = actor("g", "a1", { status: "running", name: { text: "Parser", by: "user" }, avatar: "animal/fox" }),
    a2 = actor("g", "a2", { status: "closed", last_user_message: "fix it" });
  const home = homeOf([gatherer("g", [a1, a2])]);
  const mv = { folded: new Set(["Saved", "Closed"]), got: new Map(), avatarMode: "acting" };
  const none = { focused: null, open: [] };

  it("draws a column for each group with agents, a card for each, and draws a card again only when it changed", () => {
    const host: MonitorHost = {
      ctx: ctxOf(home),
      besideKey: "⌘",
      observe: vi.fn(),
      unobserve: vi.fn(),
      foldSection: vi.fn(),
      show: vi.fn(),
      showBeside: vi.fn(),
      avatarMode: () => "acting",
    };
    boxOf();
    draw(buildMonitor(host.ctx, none, mv), host);
    expect(box.querySelector("h2")?.textContent).toBe("2 agents");
    expect([...box.querySelectorAll(".m-col")].map((c) => [c.getAttribute("aria-label"), c.className])).toEqual([
      ["Running", "m-col"],
      ["Closed", "m-col folded"],
    ]);
    const card = box.querySelector<HTMLElement>(".m-card")!;
    expect(card.dataset.key).toBe("g\u0000a1");
    expect(card.querySelector(".c-pic.acting .stage")).not.toBeNull();
    expect(card.querySelector(".c-wait")?.textContent).toBe("…"); // nothing read yet
    expect(host.observe).toHaveBeenCalledWith(card);
    // the same again: the card untouched; read since, drawn again in place
    const stage = card.querySelector(".stage");
    draw(buildMonitor(host.ctx, none, mv), host);
    expect(box.querySelector(".stage")).toBe(stage);
    const got = new Map<string, { sig: string; data: MonData | null }>([
      ["g\u0000a1", { sig: "x", data: { gatherer: "g", channel: "a1", now: { kind: "call", text: "ls" }, calls: 3 } }],
    ]);
    draw(buildMonitor(host.ctx, none, { ...mv, got }), host);
    expect(box.querySelector(".m-card")).toBe(card);
    expect(card.querySelector(".c-now.run")?.textContent).toContain("Running:ls");
    expect(card.querySelector(".c-foot")?.textContent).toBe("3 calls");
    fireEvent.click(box.querySelector(".m-col.folded .m-head")!);
    expect(host.foldSection).toHaveBeenCalledWith("Closed");
    fireEvent.click(card);
    expect(host.show).toHaveBeenCalledWith(home.gatherers[0], a1, expect.anything());
  });

  it("names an agent with no avatar by its harness's mark, and saved ones under the bookmark", () => {
    const shut = actor("g", "s", { status: "closed", harness: "claude" });
    const h = homeOf([gatherer("g", [shut])], { saved: { g: { s: "t" } } });
    const host: MonitorHost = {
      ctx: ctxOf(h),
      besideKey: "Ctrl",
      observe: vi.fn(),
      unobserve: vi.fn(),
      foldSection: vi.fn(),
      show: vi.fn(),
      showBeside: vi.fn(),
      avatarMode: () => "acting",
    };
    boxOf();
    draw(buildMonitor(host.ctx, none, { ...mv, folded: new Set() }), host);
    const col = box.querySelector('.m-col[aria-label="Saved"]')!;
    expect(col.querySelector(".m-head svg path")).not.toBeNull(); // (the bookmark)
    expect(col.querySelector(".m-card .c-pic svg.logo")?.getAttribute("aria-label")).toBe("Claude Code");
    expect(col.querySelector<HTMLElement>(".m-card")!.title).toContain("Claude Code · g · s");
  });
});
