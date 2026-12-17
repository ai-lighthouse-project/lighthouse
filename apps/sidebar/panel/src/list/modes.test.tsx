// The list's other shapes in React, drawn by their mount from their view-models with a host standing in for the page:
// the rail's tiles (the same elements from one draw to the next), the top bar's counts, the hover card (as its popup's
// page draws it). (The Monitor's: apps/monitor.)
import { fireEvent } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { flushSync } from "react-dom";
import { avatarSrc } from "@lighthouse/ui/stage/model";
import type { ExecutorAt } from "@lighthouse/ui/home/executors";
import { appListedOf, sessionOf } from "../core/api/testing";
import { mountIn } from "../page/mounts";
import { Card, type CardHost, type CardModel } from "./Card";
import { drawRail, drawTotals, forget, loadRail } from "./modes-mount";
import { buildRail } from "./rail-model";
import type { RailHost } from "./Rail";
import { actor, app, ctxOf, gatherer, viewOf } from "./testing";

const span = (cls: string) => Object.assign(document.createElement("span"), { className: cls });
/** A host with every call recorded (`calls`), building plain nodes where the page builds its own. */
function hostOf<T>(more: Record<string, unknown>): T {
  const calls: Record<string, ReturnType<typeof vi.fn>> = {};
  const base: Record<string, unknown> = {
    snapshot: false,
    hovers: () => true,
    besideKey: "⌘",
    harnessName: () => "Harness",
    ago: () => "1m ago",
    avatarSrc,
    harnessLogo: () => span("logo"),
    appFace: () => span("logo app-face"),
    appMark: () => span("t-app"),
    pinnedApps: () => [],
    icon: () => span("icon"),
    saveIcon: () => span("bookmark"),
    hideIcon: () => span("hide"),
    closeIcon: () => span("x"),
    ...more,
  };
  return new Proxy(base, {
    get: (t, k: string) => (k === "calls" ? calls : k in t ? t[k] : (calls[k] ??= vi.fn())),
  }) as T;
}
const calls = (host: unknown) => (host as { calls: Record<string, ReturnType<typeof vi.fn>> }).calls;

let box: HTMLElement;
afterEach(() => {
  forget(box);
  box.remove();
});
const boxOf = () => {
  box = document.createElement("div");
  document.body.append(box);
  return box;
};

// the card, as its popup's page draws it (popup/card.tsx): in a box of its own, drawn again in place
const cards = new Map<HTMLElement, ReturnType<typeof mountIn>>();
function drawCard(into: HTMLElement, m: CardModel, host: CardHost): void {
  let r = cards.get(into);
  if (!r) cards.set(into, (r = mountIn(into)));
  flushSync(() => r.render(<Card m={m} host={host} />));
}

describe("the rail", () => {
  beforeAll(() => loadRail()); // (its own chunk: loaded once the list is first drawn)
  const a1 = actor("g", "a1", { name: { text: "Parser", by: "user" } }),
    a2 = actor("g", "a2", { last_user_message: "fix it", status: "running" });
  const home = {
    gatherers: [gatherer("g", [a1, a2])],
    tree: { folders: [{ id: 1, parent: null, name: "F" }], filed: { a2: 1 } },
  };
  const rv = {
    show: { folders: true, saved: false, closed: false },
    busyFolded: new Set<string>(),
    at: null,
    dragging: false,
  };

  it("draws a folder's name over its tiles, the same tiles and corners from one draw to the next", () => {
    const host = hostOf<RailHost>({ ctx: ctxOf(home), dockApps: () => [] });
    drawRail(boxOf(), buildRail(ctxOf(home), viewOf(), rv), host);
    expect(box.querySelector(".r-fhead .nm")?.textContent).toBe("F"); // (busy: open)
    const tiles = [...box.querySelectorAll(".r-actor")];
    const mains = tiles.map((t) => t.querySelector(":scope > button.r-main")!);
    // (step 35) the top's tile above the folder's
    expect(mains.map((t) => t.getAttribute("aria-label"))).toEqual(["Parser, in g: Idle", "fix it, in g: Running"]);
    const bookmark = tiles[0].querySelector(":scope > button.save-btn");
    expect(box.querySelectorAll("button button, [role=button]")).toHaveLength(0); // none inside another
    drawRail(box, buildRail(ctxOf(home), viewOf({ focused: ["g", "a1"] }), rv), host);
    expect(box.querySelectorAll(".r-actor")[1]).toBe(tiles[1]);
    expect(mains[0].getAttribute("aria-current")).toBe("true");
    expect(tiles[0].querySelector(".save-btn")).toBe(bookmark);
    fireEvent.click(mains[1], { shiftKey: true });
    expect(calls(host).togglePick).toHaveBeenCalledWith(home.gatherers[0], a2);
    fireEvent.click(box.querySelector(".r-fhead")!);
    expect(calls(host).railFold).toHaveBeenCalledWith(1, true);
    fireEvent.click(box.querySelector('input[data-show="closed"]')!);
    expect(calls(host).setRailShow).toHaveBeenCalledWith("closed", true);
  });

  it("keeps the idle status during a context build and shows startup and approval dots", () => {
    const agents = [
      actor("g", "building", { building: true }),
      actor("g", "starting", { session: sessionOf({ status: "starting" }) }),
      actor("g", "asking", { status: "asking" }),
    ];
    const ctx = ctxOf({ gatherers: [gatherer("g", agents)], tree: { folders: [], filed: {} } });
    drawRail(boxOf(), buildRail(ctx, viewOf(), rv), hostOf<RailHost>({ ctx, dockApps: () => [] }));

    const dotFor = (label: string) => box.querySelector('.r-main[aria-label$="' + label + '"] .rd');
    expect(box.querySelector('.r-main[aria-label$=": Building"]')).toBeNull();
    expect(dotFor(": Idle")?.classList.contains("idle")).toBe(true);
    expect(dotFor(": Starting")?.classList.contains("building")).toBe(true);
    expect(dotFor(": Waiting for you")?.classList.contains("asking")).toBe(true);
  });
});

describe("the top bar's counts", () => {
  it("draws a count for each state an agent is in, idle only when nothing else is, and names them all", () => {
    const t = { asking: 1, error: 0, notified: 0, running: 2, background: 0, finished: 0, idle: 3 };
    drawTotals(boxOf(), t);
    expect([...box.querySelectorAll(".count")].map((c) => [c.className, c.textContent])).toEqual([
      ["count asking", "1"],
      ["count running", "2"],
    ]);
    expect(box.title).toBe("1 waiting for you · 2 running · 3 idle");
    drawTotals(box, { ...t, asking: 0, running: 0 });
    expect([...box.querySelectorAll(".count")].map((c) => c.className)).toEqual(["count idle"]);
  });
});

describe("the hover card", () => {
  const a1 = actor("g", "a1", { name: { text: "Parser", by: "user" }, last_user_message: "fix the CSV" });
  const g = gatherer("g", [a1]);
  const home = { gatherers: [g], tree: { folders: [{ id: 1, parent: null, name: "F" }], filed: { a1: 1 } } };
  const f = home.tree.folders[0];
  const parts = {
    nameNote: () => "",
    tabAt: () => null,
    cwdOf: () => "",
    tilde: (p: string) => p,
    actorLogo: () => span("logo"),
    adds: () => null,
    contributed: () => [],
    taskContributed: () => [],
    badges: () => [],
    contributionIcon: () => null,
    startInfo: () => null,
    closeAsk: () => ({ said: "closes 1 agent", where: "g" }),
    executor: () => ({ id: "x1", machine: "local", folder: "/w/csv", via: "own" }),
  };

  it("says who an agent is: its name, its group and harness, what it was asked", () => {
    drawCard(
      boxOf(),
      { what: { kind: "actor", g, a: a1, shown: false }, edit: null },
      hostOf<CardHost>({ ctx: ctxOf(home), ...parts }),
    );
    expect(box.querySelector(".c-nm")?.textContent).toBe("Parser");
    expect(box.querySelector(".c-sub")?.textContent).toBe("g · Harness");
    expect(box.querySelector(".c-asked")?.textContent).toBe("Askedfix the CSV");
  });

  it("keeps the hover card idle through a context build", () => {
    const host = hostOf<CardHost>({ ctx: ctxOf(home), ...parts });
    const target = boxOf();
    for (const building of [false, true, false]) {
      drawCard(target, { what: { kind: "actor", g, a: { ...a1, building }, shown: false }, edit: null }, host);
      expect(box.querySelector(".c-st .status.idle")?.textContent).toBe("Idle");
    }
  });

  it("an agent's: its Chat and its executor, each a button -- the executor's instance, folder and trouble (25.3, 34c)", () => {
    const machines = [
      { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
      { name: "vm", reach: ["ssh"], home: "~/.g", state: "unreachable", since: 1000, why: "gone", there: null },
    ];
    const host = hostOf<CardHost>({ ctx: ctxOf({ ...home, machines }), ...parts, tilde: (p: string) => `~${p}` });
    drawCard(boxOf(), { what: { kind: "actor", g, a: a1, shown: false }, edit: null }, host);
    const rows = [...box.querySelectorAll(".c-parts .c-row")].map((r) => r.textContent);
    expect(rows).toEqual(["Chat", "Its commands on This Lighthouse · ~/w/csv"]); // (this home's folder, as ~/)
    fireEvent.click(box.querySelector(".c-parts .c-chat")!);
    expect(calls(host).pick).toHaveBeenCalledWith("g", "a1", expect.anything());
    fireEvent.click(box.querySelector(".c-parts .c-exec")!);
    expect(calls(host).executorPress).toHaveBeenCalledWith(g, a1);
    // on a machine it cannot reach now: said so; another machine's folder as it is there
    const far = { ...parts, executor: () => ({ id: "x2", machine: "vm", folder: "~/csv", via: "own" }) };
    drawCard(
      boxOf(),
      { what: { kind: "actor", g, a: a1, shown: false }, edit: null },
      hostOf<CardHost>({ ctx: ctxOf({ ...home, machines }), ...far }),
    );
    expect(box.querySelector(".c-exec")?.textContent).toBe("Its commands on vm · ~/csvunreachable since 1m ago");
    expect(box.querySelector(".c-exec .trouble")?.textContent).toBe("unreachable since 1m ago");
    // (34c) this home is This Lighthouse, whatever its machine is called (step 27's label: Settings -> Machines')
    const named = [{ ...machines[0], label: "gcpvm" }, machines[1]];
    drawCard(
      boxOf(),
      { what: { kind: "actor", g, a: a1, shown: false }, edit: null },
      hostOf<CardHost>({ ctx: ctxOf({ ...home, machines: named }), ...parts, tilde: (p: string) => `~${p}` }),
    );
    expect(box.querySelector(".c-exec .nm")?.textContent).toBe("Its commands on This Lighthouse · ~/w/csv");
    // a long folder: cut at its start, whole in its title
    const deep = "/srv/projects/2026/the-parser/checkouts/main";
    const long = { ...parts, executor: () => ({ id: "x3", machine: "local", folder: deep, via: "own" }) };
    drawCard(
      boxOf(),
      { what: { kind: "actor", g, a: a1, shown: false }, edit: null },
      hostOf<CardHost>({ ctx: ctxOf(home), ...long }),
    );
    expect(box.querySelector(".c-exec .nm")?.textContent).toBe(
      "Its commands on This Lighthouse · …026/the-parser/checkouts/main",
    );
    expect(box.querySelector(".c-exec")?.getAttribute("title")).toContain(deep);
    // (32.3d1) an agent run on a client: said first, its executor there with it; one moved elsewhere named after it
    const onClient = { ...a1, session: { ...(a1.session ?? {}), machine: "vm" } } as typeof a1;
    drawCard(
      boxOf(),
      { what: { kind: "actor", g, a: onClient, shown: false }, edit: null },
      hostOf<CardHost>({ ctx: ctxOf({ ...home, machines }), ...far }),
    );
    expect(box.querySelector(".c-exec .nm")?.textContent).toBe("Runs on vm · ~/csv");
    expect((box.querySelector(".c-exec") as HTMLElement).dataset.runsOn).toBe("vm");
    expect(box.querySelector(".c-exec .trouble")?.textContent).toBe("unreachable since 1m ago");
    drawCard(
      boxOf(),
      { what: { kind: "actor", g, a: onClient, shown: false }, edit: null },
      hostOf<CardHost>({ ctx: ctxOf({ ...home, machines }), ...parts, tilde: (p: string) => `~${p}` }),
    );
    expect(box.querySelector(".c-exec .nm")?.textContent).toBe(
      "Runs on vm · Its commands on This Lighthouse · ~/w/csv",
    );
  });

  it("a task's: each agent's executor on a small line under its row, a click its picker; an app none (25.5)", () => {
    const a2 = actor("g", "a2", { name: { text: "Writer", by: "user" } });
    const gg = gatherer("g", [a1, a2]);
    const executor = (id: string) => app("g", id, { app: appListedOf("executor", { label: "Executor", panel: null }) });
    const pad = app("g", "p1", { app: appListedOf("notepad", { label: "Notepad", panel: "panel/index.html" }) });
    const machines = [
      { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
      { name: "vm", reach: ["ssh"], home: "~/.g", state: "unreachable", since: 1000, why: "gone", there: null },
    ];
    const tasked = { a1: 1, "app:x1": 1, a2: 1, "app:x2": 1, "app:p1": 1 };
    const ctx = ctxOf(
      { gatherers: [gg], machines, tasks: { tasks: [{ id: 1, name: "Trip" }], tasked } },
      { apps: { g: [executor("x1"), executor("x2"), pad] } },
    );
    const where: Record<string, ExecutorAt> = {
      a1: { id: "x1", machine: "local", folder: "/w/csv", via: "own" },
      a2: { id: "x2", machine: "vm", folder: "~/csv", via: "own" },
    };
    const host = hostOf<CardHost>({
      ctx,
      ...parts,
      tilde: (p: string) => `~${p}`,
      executor: (_g: unknown, a: { channel: string }) => where[a.channel],
    });
    drawCard(boxOf(), { what: { kind: "task", g: gg, t: { id: 1, name: "Trip" } }, edit: null }, host);
    // under each agent's row its executor -- This Mac's folder as ~/, another machine's trouble said -- and the app's
    // row none; the executors themselves no rows (no panel)
    const tree = [...box.querySelectorAll(".c-tree > *")].map((r) =>
      r.classList.contains("c-under") ? `  ${r.textContent}` : (r.querySelector(".nm")?.textContent ?? ""),
    );
    expect(tree).toEqual([
      "Parser",
      "  Its commands on This Lighthouse · ~/w/csv",
      "Writer",
      "  Its commands on vm · ~/csvunreachable since 1m ago",
      "Notepad",
    ]);
    fireEvent.click(box.querySelectorAll(".c-tree .c-exec.c-under")[1]);
    expect(calls(host).executorPress).toHaveBeenCalledWith(gg, a2);
    expect(calls(host).pick?.mock.calls ?? []).toEqual([]); // (not its Chat: its executor's picker)
    // a snapshot's card: nothing to press, no executor lines
    drawCard(
      boxOf(),
      { what: { kind: "task", g: gg, t: { id: 1, name: "Trip" } }, edit: null },
      hostOf<CardHost>({ ctx, ...parts, snapshot: true }),
    );
    expect(box.querySelectorAll(".c-under")).toHaveLength(0);
  });

  it("a folder's, live: its buttons and tree; its name box and its question stay the same elements, drawn again", () => {
    const host = hostOf<CardHost>({ ctx: ctxOf(home), ...parts });
    const w = { kind: "folder" as const, g, f, live: true, opened: new Set<number>(), asking: false, here: false };
    const edit = { n: 1, g: "", id: 1, parent: null, value: "F" };
    drawCard(boxOf(), { what: w, edit }, host);
    const input = box.querySelector<HTMLInputElement>("input.c-box")!;
    expect(input).toBe(document.activeElement); // focused as it opens
    expect(box.querySelector(".c-edit")?.textContent).toBe("The folder's name");
    expect(box.querySelector(".c-tree .c-row .nm")?.textContent).toBe("Parser");
    drawCard(box, { what: { ...w, asking: true }, edit }, host);
    expect(box.querySelector("input.c-box")).toBe(input);
    expect(box.querySelector(".f-ask")?.textContent).toContain("This closes 1 agent.");
    fireEvent.click(box.querySelector('[data-ask="cancel"]')!);
    expect(calls(host).closeCancel).toHaveBeenCalled();
    fireEvent.click(box.querySelector(".c-acts .act.new")!);
    expect(calls(host).editIn).toHaveBeenCalledWith({ g: "", id: null, parent: 1 });
  });

  it("a folder's: every group's agents filed in it listed in its tree, as its rows are in the list (step 35)", () => {
    const b1 = actor("h", "b1", { name: { text: "Blog post", by: "user" } });
    const ctx = ctxOf({
      gatherers: [gatherer("g", []), gatherer("h", [b1])],
      tree: { folders: [{ id: 1, parent: null, name: "Drafts", group: "g" }], filed: { b1: 1 } },
    });
    const host = hostOf<CardHost>({ ctx, ...parts });
    const own = ctx.home.gatherers.find((x) => x.name === "g")!;
    const drafts = { id: 1, parent: null, name: "Drafts" };
    const w = {
      kind: "folder" as const,
      g: own,
      f: drafts,
      live: true,
      opened: new Set<number>(),
      asking: false,
      here: false,
    };
    drawCard(boxOf(), { what: w, edit: null }, host);
    expect(box.querySelector(".c-st")).toBeNull(); // not "Empty"
    const row = box.querySelector<HTMLElement>(".c-tree .c-row")!;
    expect(row.querySelector(".nm")?.textContent).toBe("Blog post");
    fireEvent.click(row); // shown as an actor of its own group
    expect(calls(host).pick).toHaveBeenCalledWith("h", "b1", expect.anything());
  });
});
