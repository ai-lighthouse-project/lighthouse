// An app's pane minimized (protocol 1.3; host.ts's `minimized`), as the layout tells it: its own small form, its frame
// as tall as the panel asks (clamped), for an app whose manifest's [panel] says compact; else the page's one-line bar
// in its frame's place -- the app's mark, its name, its notices' count -- its frame kept, not drawn; the way back and
// its × beside either. Its minimize button only where the layout lets it be minimized; its own ask goes to the layout.
import { describe, expect, it, vi } from "vitest";
import { appListedOf } from "../../core/lighthouse/testing";
import type { Instance } from "../../core/model/types";
import { AppPane, COMPACT, type PaneHooks } from "./host";

// jsdom does not supply matchMedia. The layout reads the viewport query at module load.
vi.hoisted(() => {
  vi.stubGlobal("matchMedia", (media: string) => Object.assign(new EventTarget(), { media, matches: false }));
});

// the features' parts this test stands in for, filled by each test as it needs them (the layout's whole graph not loaded)
vi.mock("../layout/provide", () => ({ layout: {}, home: {} }));

const inst: Instance = {
  id: "i1",
  app: "scribe",
  gatherer: "g",
  folder: "/w/demo",
  title: "Scribe",
  data: {},
  name: "",
};
function paneOf(more: Partial<Parameters<typeof appListedOf>[1]> = {}, hooks: Partial<PaneHooks> = {}) {
  const h = {
    close: vi.fn(),
    intent: vi.fn(),
    selection: () => null,
    agentState: () => null,
    focusAgent: vi.fn(),
    setMin: vi.fn(() => true),
    notices: () => 3,
    ...hooks,
  } as PaneHooks;
  const app = appListedOf("scribe", { label: "Scribe", ...more });
  const p = new AppPane(app, { ...inst, app: app.name }, h, document.body);
  return { p, h };
}

describe("an app's pane minimized", () => {
  it("is the page's bar, an app with no small form of its own: its mark, its name, its notices -- its frame kept", () => {
    const { p, h } = paneOf({ mark: true });
    const frame = p.frame;
    p.minimized(true, true);
    expect(p.node.classList.contains("mini")).toBe(true);
    expect(p.node.classList.contains("compact")).toBe(false);
    expect(p.frame).toBe(frame); // (the same frame, not drawn: CSS's .mini:not(.compact))
    expect(frame.isConnected).toBe(true);
    const say = p.node.querySelector<HTMLButtonElement>(".app-mini .app-mini-say")!;
    expect(say.querySelector("img.app-mini-mark")!.getAttribute("src")).toBe("/apps/mark/scribe.svg");
    expect(say.querySelector(".app-mini-name")!.textContent).toBe("Scribe · demo");
    expect(say.querySelector(".app-mini-count")!.textContent).toBe("3");
    say.click();
    expect(h.setMin).toHaveBeenLastCalledWith(false);
    p.node.querySelector<HTMLButtonElement>(".app-mini-back")!.click();
    expect(h.setMin).toHaveBeenCalledTimes(2);
    p.node.querySelector<HTMLButtonElement>(".app-mini-x")!.click();
    expect(h.close).toHaveBeenCalled();
    p.minimized(false, true);
    expect(p.node.querySelector(".app-mini")).toBeNull();
    p.destroy();
  });

  it("its notices' count drawn again as they change; none, no count; no mark, its first letter", () => {
    let n = 2;
    const { p } = paneOf({}, { notices: () => n });
    p.minimized(true, true);
    expect(p.node.querySelector(".app-mini-count")!.textContent).toBe("2");
    expect(p.node.querySelector("span.app-mini-mark")!.textContent).toBe("S");
    n = 0;
    p.drawMini();
    expect(p.node.querySelector(".app-mini-count")).toBeNull();
    p.destroy();
  });

  it("is its own small form, an app that has one: its frame as tall as it asks, within the page's least and most", () => {
    const { p } = paneOf({ compact: true });
    expect(p.node.style.getPropertyValue("--compact-h")).toBe(`${COMPACT.first}px`);
    p.minimized(true, true);
    expect(p.node.classList.contains("compact")).toBe(true);
    expect(p.node.querySelector(".app-mini-say")).toBeNull(); // (no bar: the way back and its × alone)
    expect(p.node.querySelectorAll(".app-mini > button")).toHaveLength(2);
    expect(p.compact(64)).toBe(64);
    expect(p.node.style.getPropertyValue("--compact-h")).toBe("64px");
    expect(p.compact(1000)).toBe(COMPACT.most);
    expect(p.compact(3)).toBe(COMPACT.least);
    p.destroy();
    const { p: bar } = paneOf();
    expect(() => bar.compact(64)).toThrow(/says no \[panel\] compact/);
    bar.destroy();
  });

  it("offers its minimize button only where the layout lets it be minimized; its own ask goes to the layout", () => {
    const { p, h } = paneOf({}, { setMin: vi.fn(() => false) });
    const button = p.node.querySelector<HTMLButtonElement>(".app-min")!;
    expect(button.hidden).toBe(true);
    p.minimized(false, true);
    expect(button.hidden).toBe(false);
    expect(button.getAttribute("aria-label")).toBe("Collapse Scribe");
    button.click();
    expect(h.setMin).toHaveBeenLastCalledWith(true);
    p.minimized(true, true);
    expect(button.hidden).toBe(true);
    p.minimized(false, false);
    expect(button.hidden).toBe(true);
    expect(p.askMode("compact")).toBe("whole"); // (the layout said no)
    expect(() => p.askMode("tiny")).toThrow(/"whole" or "compact"/);
    p.destroy();
  });
});
