// The apps' contributions as the page draws them (protocol 1.4): followed through the system tier's
// contributions.watch, offered at a menu point where a `when` holds of its facts, run through commands.run with what
// they were picked on alone, the palette's commands found by what is typed, the top bar's items drawn.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeLighthouse } from "../../core/lighthouse/testing";
import { layout } from "../layout/provide";
import { closePalette, isOpen, isPaletteKey, matching, openPalette } from "./palette";
import { offeredAt, paletteCommands } from "./points";
import { setContributed, type Contributed } from "./store";
import { drawStatus } from "./top";

// the features' parts this test stands in for, filled by each test as it needs them (the layout's whole graph not loaded)
vi.mock("../layout/provide", () => ({ layout: {}, home: {} }));

const BEACON: Contributed = {
  commands: [
    { app: "beacon", label: "Beacon", name: "tidy", title: "Tidy up", icon: "sparkle", palette: true },
    { app: "beacon", label: "Beacon", name: "sum", title: "Sum up this agent", icon: "", palette: false },
    { app: "notes", label: "Notes", name: "jot", title: "Jot it down", icon: "file", palette: true },
  ],
  menus: [
    { app: "beacon", command: "sum", on: "actor.row", when: "status == 'idle' && !coordinator" },
    { app: "beacon", command: "tidy", on: "panel", when: "own" },
    { app: "notes", command: "jot", on: "actor.row", when: "attached" },
  ],
  badges: [
    {
      app: "beacon",
      label: "Beacon",
      badge: "notes",
      title: "Notes about it",
      icon: "",
      group: "g",
      channel: "c1",
      value: "3",
      tip: "three notes",
    },
  ],
  status: [
    {
      app: "beacon",
      label: "Beacon",
      item: "kept",
      title: "Notes kept",
      icon: "check",
      command: "tidy",
      text: "4 kept",
      tip: "",
    },
  ],
};

describe("the apps' contributions, as the page draws them", () => {
  beforeEach(() => setContributed(BEACON));
  afterEach(() => {
    setContributed(null);
    closePalette();
    document.body.replaceChildren();
  });

  it("offers a menu's commands where their `when` holds of what it is on, each app its own facts", () => {
    const idle = (app: string) => ({ status: "idle", coordinator: false, attached: app === "notes" });
    expect(offeredAt("actor.row", idle, { channel: "c1", group: "g" }).map((o) => o.command)).toEqual(["sum", "jot"]);
    const busy = (app: string) => ({ status: "running", coordinator: false, attached: app !== "notes" });
    expect(offeredAt("actor.row", busy, { channel: "c1", group: "g" })).toEqual([]);
    expect(offeredAt("panel", (app) => ({ app: "notes", own: app === "notes" }), {}).length).toBe(0);
    expect(offeredAt("panel", (app) => ({ app: "beacon", own: app === "beacon" }), {})[0].title).toBe("Tidy up");
  });

  it("runs a command picked with what it was picked on, and its point, alone", async () => {
    const fake = fakeLighthouse({ answers: { "commands.run": (a: Record<string, unknown>) => ({ ran: a }) } });
    const [o] = offeredAt("actor.row", () => ({ status: "idle", coordinator: false }), { channel: "c1", group: "g" });
    expect(await o.run()).toEqual({
      ran: { app: "beacon", command: "sum", target: { channel: "c1", group: "g", point: "actor.row" } },
    });
    const [p] = paletteCommands();
    await p.run();
    expect(fake.made("commands.run").at(-1)).toEqual({ app: "beacon", command: "tidy", target: { point: "palette" } });
  });

  it("opens the place in its own app a command's answer names ({link}), and no other app's", async () => {
    const opened: string[] = [];
    (layout as Record<string, unknown>).openLink = (href: string) => opened.push(href);
    fakeLighthouse({ answers: { "commands.run": () => ({ link: "ag://beacon/task/g/t3" }) } });
    const [tidy, jot] = paletteCommands();
    expect(await tidy.run()).toEqual({ link: "ag://beacon/task/g/t3" });
    await jot.run(); // (Notes' command, answering Beacon's link: not Notes' to open)
    expect(opened).toEqual(["ag://beacon/task/g/t3"]);
    delete (layout as Record<string, unknown>).openLink;
  });

  it("says a command's refusal in its app's words, and answers nothing", async () => {
    fakeLighthouse({
      answers: {
        "commands.run": () => {
          throw new Error("nothing to tidy");
        },
      },
    });
    expect(await paletteCommands()[0].run()).toBeNull();
    expect(document.querySelector(".contrib-said")?.textContent).toBe("Beacon: nothing to tidy");
  });

  it("lists the palette's commands, found by the words typed, a title starting so first", () => {
    const all = paletteCommands();
    expect(all.map((o) => o.command)).toEqual(["tidy", "jot"]); // (not "sum": not in the palette)
    expect(matching(all, "").length).toBe(2);
    expect(matching(all, "jot").map((o) => o.command)).toEqual(["jot"]);
    expect(matching(all, "notes").map((o) => o.command)).toEqual(["jot"]); // its app's name
    expect(matching(all, "t").map((o) => o.command)).toEqual(["tidy", "jot"]);
    expect(matching(all, "zzz")).toEqual([]);
  });

  it("opens the palette, moves through it by keys, runs the one picked and closes", async () => {
    const fake = fakeLighthouse({ answers: { "commands.run": null } });
    openPalette();
    expect(isOpen()).toBe(true);
    const q = document.querySelector<HTMLInputElement>(".palette-q")!;
    expect(document.activeElement).toBe(q);
    expect([...document.querySelectorAll(".palette-title")].map((x) => x.textContent)).toEqual([
      "Tidy up",
      "Jot it down",
    ]);
    q.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    expect(document.querySelector("[aria-selected=true] .palette-title")?.textContent).toBe("Jot it down");
    q.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    expect(isOpen()).toBe(false);
    await Promise.resolve();
    expect(fake.made("commands.run").at(-1)).toMatchObject({ app: "notes", command: "jot" });
    openPalette();
    document
      .querySelector<HTMLInputElement>(".palette-q")!
      .dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(isOpen()).toBe(false);
  });

  it("its key: ⌘⇧Space on a Mac, Ctrl+Shift+Space elsewhere -- no browser's", () => {
    const k = (o: Partial<KeyboardEvent>) =>
      isPaletteKey({ code: "Space", key: " ", shiftKey: false, altKey: false, metaKey: false, ctrlKey: false, ...o });
    const mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
    expect(k({ shiftKey: true, [mac ? "metaKey" : "ctrlKey"]: true })).toBe(true);
    expect(k({ [mac ? "metaKey" : "ctrlKey"]: true })).toBe(false); // (Spotlight's, the input source's)
    expect(k({ shiftKey: true, metaKey: true, ctrlKey: true })).toBe(false);
  });

  it("draws the top bar's items -- pressed, its command -- and the palette's button; none, nothing", async () => {
    const fake = fakeLighthouse({ answers: { "commands.run": null } });
    const slot = document.createElement("div");
    drawStatus(slot);
    const item = slot.querySelector<HTMLButtonElement>(".top-item")!;
    expect(item.textContent).toBe("4 kept");
    expect(item.title).toBe("Beacon · Notes kept");
    item.click();
    await Promise.resolve();
    expect(fake.made("commands.run").at(-1)).toEqual({
      app: "beacon",
      command: "tidy",
      target: { point: "status", item: "kept" },
    });
    expect(slot.querySelector(".top-palette")).not.toBeNull();
    setContributed(null);
    drawStatus(slot);
    expect(slot.childElementCount).toBe(0);
    // the overlay's apps alone (the Monitor): in the palette, but no button for it
    Object.assign(layout, { overlayApps: () => [{ name: "monitor", label: "Monitor" }] });
    expect(paletteCommands().map((c) => c.title)).toEqual(["Open Monitor"]);
    drawStatus(slot);
    expect(slot.childElementCount).toBe(0);
    Object.assign(layout, { overlayApps: () => [] });
  });
});
