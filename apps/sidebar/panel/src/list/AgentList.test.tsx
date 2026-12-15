// The list in React, drawn by its mount from a view-model, with a host standing in for the page: what it draws, what a
// press calls, and that a row stays the same element -- in focus -- as the list is drawn again.
import { fireEvent } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { avatarSrc } from "@galaxia/ui/stage/model";
import type { ListHost } from "./host";
import { buildList } from "./model";
import { drawList } from "./mount";
import { actor, app, ctxOf, gatherer, viewOf } from "./testing";
import type { Actor } from "./types";

const span = (cls: string) => Object.assign(document.createElement("span"), { className: cls });
/** A host with every call recorded (`calls`), building plain nodes where the page builds its own. */
function hostOf(more: Partial<ListHost> = {}): ListHost {
  const calls: Record<string, ReturnType<typeof vi.fn>> = {};
  const base: Partial<ListHost> = {
    snapshot: false,
    hovers: () => true,
    besideKey: "⌘",
    harnessName: () => "Harness",
    ago: () => "1m ago",
    nameNote: () => "",
    taskKind: (k) => k || "",
    avatarSrc: (a) => avatarSrc(a),
    aloneMenu: () => null,
    dockApps: () => [],
    listButtons: () => ({ mode: "list", hidden: false, pane: false }),
    iconPath: () => "M2 2h12",
    startMenu: () => ({
      key: "start:1",
      busy: false,
      off: false,
      title: "New in F",
      label: "New in F",
      head: "New in F",
      items: [{ text: "Claude Code", run: () => {} }],
    }),
    folderMore: () => ({ head: "F", items: [{ text: "Hide", run: () => {} }] }),
    newForm: () => document.createElement("form"),
    formAt: () => "",
    harnessLogo: () => span("logo"),
    appFace: () => span("logo app-face"),
    appMark: () => span("t-app"),
    icon: () => span("icon"),
    saveIcon: () => span("bookmark"),
    hideIcon: () => span("hide"),
    closeIcon: () => span("x"),
    crew: () => null,
    contributed: () => [],
    taskContributed: () => [],
    badges: () => [],
    contributionIcon: () => null,
    renaming: () => null,
    folderEditing: () => null,
    closeAsk: () => ({ said: "closes it", where: "g" }),
    ...more,
  };
  return new Proxy(base, {
    get: (t, k: string) => (k === "calls" ? calls : k in t ? t[k as keyof ListHost] : (calls[k] ??= vi.fn())),
  }) as ListHost;
}
const calls = (host: ListHost) => (host as unknown as { calls: Record<string, ReturnType<typeof vi.fn>> }).calls;

let box: HTMLElement;
afterEach(() => box?.remove());
function draw(
  home: Parameters<typeof ctxOf>[0],
  host: ListHost,
  view = viewOf(),
  apps = { g: [app("g", "i1", { title: "Shop" })] },
) {
  box ??= document.createElement("aside");
  if (!box.isConnected) document.body.append(box);
  drawList(box, buildList(ctxOf(home, { apps }), view), host);
  return box;
}

describe("a folder's counts", () => {
  const chips = (el: Element | null) =>
    [...(el?.querySelectorAll(".count") || [])].map((c) => [c.className, c.textContent, c.getAttribute("title")]);
  it("draw every state the top bar does, a coordinator agent over the folder counted, idle only when nothing else is", () => {
    const g = gatherer("g", [
      actor("g", "r", { status: "running" }),
      actor("g", "b", { status: "background" }),
      actor("g", "i", {}),
      actor("g", "k", { role: "coordinator", over: "folder:1", status: "running" }),
      actor("g", "q", { status: "asking" }), // at the list's top
    ]);
    const tree = { folders: [{ id: 1, parent: null, name: "F" }], filed: { r: 1, b: 1, i: 1 } };
    const aside = draw({ gatherers: [g], tree }, hostOf());
    expect(chips(aside.querySelector(".folder-line"))).toEqual([
      ["count running", "2", "2 of 4 agents running"],
      ["count background", "1", "1 of 4 agents running in the background"],
    ]);
    const idle = gatherer("g", [actor("g", "i", {})]);
    const at = draw({ gatherers: [idle], tree: { ...tree, filed: { i: 1 } } }, hostOf());
    expect(chips(at.querySelector(".folder-line"))).toEqual([["count idle", "1", "1 of 1 agent idle"]]);
  });
});

describe("the list in React", () => {
  const a1 = actor("g", "a1", { name: { text: "Parser", by: "user" }, created: 2 }),
    a2 = actor("g", "a2", { last_user_message: "fix it", created: 1, status: "running" });
  const home = { start_group: "g", gatherers: [gatherer("g", [a1, a2])] };

  it("draws the head, the top's rows each a box of buttons, and no group's box (step 35)", () => {
    const host = hostOf();
    const aside = draw(home, host);
    expect(aside.querySelector(".aside-head h2")?.textContent).toBe("Apps and agents"); // (44.8: a screen reader's)
    expect(aside.querySelector(".gatherer-row")).toBeNull();
    // (DESIGN.md 44.8) its Apps part first -- its line, its apps -- then "Agents" over the agents
    expect(
      [...aside.querySelectorAll(".part-heading .part-name, .part-heading.dock-heading")].map((e) => e.textContent),
    ).toEqual(["Apps", "Agents"]);
    expect(aside.querySelector("#apps-part button.list-part")).toBeNull();
    const folderButton = aside.querySelector<HTMLButtonElement>('#agents-part button[aria-label="New folder"]');
    expect(folderButton).not.toBeNull();
    expect(aside.querySelectorAll('button[aria-label="New folder"]')).toHaveLength(1);
    fireEvent.click(folderButton!);
    expect(calls(host).newFolder).toHaveBeenCalledOnce();
    const rows = [...aside.querySelectorAll("div.agent")];
    expect(rows.map((r) => r.getAttribute("data-key"))).toEqual(["g/a1", "g/a2"]);
    expect(rows[0].closest("#apps-part")).toBeNull();
    expect(rows.map((r) => r.querySelector(":scope > button.a-main .name")?.className)).toEqual([
      "name",
      "name unnamed",
    ]);
    expect(rows[1].querySelector(":scope > .a-main > .dot")?.getAttribute("aria-label")).toBe("Running");
    // its own buttons beside its main one, real buttons each with its name: none inside another
    expect(rows[0].querySelector(":scope > .a-acts > button.save-btn")?.getAttribute("aria-label")).toBe(
      "Save for later",
    );
    expect(aside.querySelectorAll("button button, [role=button]")).toHaveLength(0);
  });

  it("draws folder buttons and omits inline group labels", () => {
    const h1 = actor("h", "h1", { created: 3 });
    const tree = { folders: [{ id: 1, parent: null, name: "F", group: "h" }], filed: { h1: 1, a2: 1 } };
    const aside = draw(
      { ...home, gatherers: [...home.gatherers, gatherer("h", [h1], { title: "Lab" })], tree },
      hostOf(),
      viewOf({ foldersOpen: new Set(["1"]) }),
    );
    expect(aside.querySelector(".folder-line .fbtn")?.textContent?.trim()).toBe("▶F");
    expect([...aside.querySelectorAll(".folder-line .f-acts > *")].map((n) => n.className)).toEqual([
      "act start new-actor new-more",
      "act row-more",
      "act folder-act close",
    ]);
    const said = (k: string) => aside.querySelector(`[data-key="${k}"] .row-sub`)?.textContent ?? null;
    expect([said("h/h1"), said("g/a2"), said("g/a1")]).toEqual([null, null, null]);
  });

  it("(step 34c) shows the Lighthouse instance an agent runs on across groups", () => {
    const on = (a: Actor) => ({ ...a, session: { ...a.session!, machine: "mac-client" } }) as Actor;
    const h1 = on(actor("h", "h1", { created: 3 }));
    const gs = home.gatherers.map((g) =>
      g.name === "g"
        ? { ...g, agents: g.agents.map((a) => (a.channel === "a2" || a.channel === "a1" ? on(a) : a)) }
        : g,
    );
    const tree = { folders: [{ id: 1, parent: null, name: "F", group: "h" }], filed: { h1: 1, a2: 1 } };
    const aside = draw(
      { ...home, gatherers: [...gs, gatherer("h", [h1], { title: "Lab" })], tree },
      hostOf(),
      viewOf({ foldersOpen: new Set(["1"]) }),
    );
    const parts = (k: string) =>
      [...aside.querySelectorAll(`[data-key="${k}"] .row-sub > *`)].map((n) => `${n.className}: ${n.textContent}`);
    expect(parts("g/a2")).toEqual(["row-on: on mac-client"]);
    expect(parts("g/a1")).toEqual(["row-on: on mac-client"]);
    expect(parts("h/h1")).toEqual(["row-on: on mac-client"]);
  });

  it("(step 43, I3) says the other Lighthouse instance of this server an agent runs on, and that it isn't running", () => {
    const on = (a: Actor, up: boolean | null) => ({ ...a, instance: { name: "b", home: "/h/b", up } }) as Actor;
    const gs = home.gatherers.map((g) =>
      g.name === "g"
        ? {
            ...g,
            agents: g.agents.map((a) => (a.channel === "a2" ? on(a, true) : a.channel === "a1" ? on(a, false) : a)),
          }
        : g,
    );
    const aside = draw({ ...home, gatherers: gs }, hostOf());
    const tag = (k: string) => aside.querySelector<HTMLElement>(`[data-key="${k}"] .row-peer`);
    expect(tag("g/a2")?.textContent).toBe("on b");
    expect(tag("g/a2")?.title).toBe("It runs on b, another Lighthouse of this server: only b drives it");
    expect(tag("g/a1")?.textContent).toBe("on b · not running");
    expect(tag("g/a1")?.className).toBe("row-on row-peer down");
    expect(tag("g/a1")?.title).toContain("b isn't running, so neither is it");
    expect(aside.querySelectorAll(".row-peer").length).toBe(2); // (this instance's own: none)
  });

  it("offers in a task's menu what apps offer at the point `task`, for that task", () => {
    const tasked = { ...home, tasks: { tasks: [{ id: 3, name: "Pair" }], tasked: { a1: 3, a2: 3, "app:i1": 3 } } };
    expect(draw(tasked, hostOf()).querySelector('[data-key="g/task:3"] .row-more')).toBeNull(); // none offered
    const run = vi.fn(() => Promise.resolve(null));
    const host = hostOf({
      taskContributed: (_g, r) =>
        r.t.id === 3 ? [{ app: "box", label: "Box", command: "go", title: "Run it elsewhere", icon: "play", run }] : [],
    });
    const more = draw(tasked, host).querySelector('[data-key="g/task:3"] > .a-acts > .row-more');
    expect(more?.getAttribute("aria-label")).toBe("Apps' commands");
  });

  it("folds Agents independently and keeps the shown agent accessible", () => {
    const host = hostOf();
    const aside = draw(home, host);
    fireEvent.click(aside.querySelector("#agents-part button.list-part")!);
    expect(calls(host).toggleAgents).toHaveBeenCalled();
    const folded = draw(home, host, viewOf({ agentsFolded: true, focused: ["g", "a1"], selected: ["g", "a1"] }));
    expect(folded.querySelector("#agents-part button.list-part")?.getAttribute("aria-expanded")).toBe("false");
    expect(folded.querySelector('[data-key="g/a1"]')).not.toBeNull();
    expect(folded.querySelector('[data-key="g/a2"]')).toBeNull();
  });

  it("minimizes an agent pane without closing its agent", () => {
    const host = hostOf();
    const aside = draw(home, host, viewOf({ open: [["g", "a1"]], appSelected: "i1" }));
    for (const selector of ['[data-key="g/a1"]']) {
      const row = aside.querySelector(selector)!;
      fireEvent.click(row.querySelector(".minimize-btn")!);
    }
    expect(calls(host).minimize.mock.calls).toEqual([["g", "a1"]]);
    expect(calls(host).closeActor).toBeUndefined();
    expect(calls(host).closeApp).toBeUndefined();
  });
  it("shows agent faces and task actions on an app-linked task", () => {
    const tasked = { ...home, tasks: { tasks: [{ id: 3, name: "Mail" }], tasked: { a1: 3, a2: 3, "app:i1": 3 } } };
    const row = draw(tasked, hostOf()).querySelector('[data-key="g/task:3"]')!;
    expect(row.querySelector(".app-face")).toBeNull();
    expect(row.querySelectorAll(".t-faces .t-face")).toHaveLength(2);
    expect(row.querySelector('[aria-label="Close Mail"]')).toBeNull();
    expect(row.querySelector(".save-btn")).toBeNull();
    const host = hostOf();
    const saved = draw({ ...tasked, saved: { g: { a1: "2026-01-01", a2: "2026-01-01" } } }, host);
    const mark = saved.querySelector('[data-key="g/task:3"] > .a-acts > .save-btn.on')!;
    expect(mark.getAttribute("aria-label")).toBe("Unsave the task");
    fireEvent.click(mark);
    expect(calls(host).saveTask).toHaveBeenCalledWith("g", 3, false);
    // (44.8) its agents under Agents, each its own row: no bookmark, as they go with their app -- one saved, its own
    const agents = draw(tasked, hostOf());
    expect(agents.querySelector('[data-key="g/task:3"]')!.closest("#apps-part")).toBeNull();
    expect(agents.querySelector('[data-key="g/a1"] .save-btn')).toBeNull();
    const kept = draw({ ...tasked, saved: { g: { a1: "2026-01-01" } } }, hostOf());
    expect(kept.querySelector('[data-key="g/a1"] .save-btn.on')).not.toBeNull();
    expect(agents.querySelector('[data-key="g/a1"]')?.getAttribute("data-of-app")).toBe("true");
    // an app with no panel (its task alone shown): its row in the Apps part, its agents' faces; they each theirs too
    const bare = { ...home, tasks: { tasks: [{ id: 3, name: "Pair" }], tasked: { a1: 3, a2: 3 } } };
    const drawn = draw(bare, hostOf());
    const faces = drawn.querySelector('[data-key="g/task:3"]')!;
    expect(faces.querySelectorAll(".t-faces .t-face")).toHaveLength(2);
    expect(faces.querySelector(".app-face")).toBeNull();
    expect(drawn.querySelector('[data-key="g/a1"]')?.getAttribute("data-of-app")).toBeNull(); // (no app shown)
  });

  it("calls the page for a press: a row shows its agent, its bookmark saves it, a folder's caret folds it", () => {
    const host = hostOf();
    const aside = draw(home, host);
    fireEvent.click(aside.querySelector('[data-key="g/a1"] > .a-main')!);
    expect(calls(host).pick).toHaveBeenCalledWith("g", "a1", expect.anything());
    fireEvent.click(aside.querySelector('[data-key="g/a1"] .save-btn')!);
    expect(calls(host).setSaved).toHaveBeenCalledWith("g", a1, true);
    expect(calls(host).pick).toHaveBeenCalledTimes(1); // its own button: not the row's
    fireEvent.click(aside.querySelector('[data-key="g/a1"] > .a-main')!, { shiftKey: true });
    expect(calls(host).togglePick).toHaveBeenCalledWith(home.gatherers[0], a1);
    const filed = draw({ ...home, tree: { folders: [{ id: 1, parent: null, name: "F" }], filed: {} } }, host);
    fireEvent.click(filed.querySelector(".folder-line .fbtn")!);
    expect(calls(host).toggleFolder).toHaveBeenCalledWith(1);
  });

  it("keeps each row the same element as the list is drawn again: in focus, it stays so", () => {
    const host = hostOf();
    const aside = draw(home, host);
    const row = aside.querySelector<HTMLElement>('[data-key="g/a2"]')!;
    const main = row.querySelector<HTMLElement>(":scope > .a-main")!;
    main.focus();
    const later = { ...home, gatherers: [gatherer("g", [a1, { ...a2, status: "idle" }])] };
    draw(later, host);
    expect(aside.querySelector('[data-key="g/a2"]')).toBe(row);
    expect(document.activeElement).toBe(main);
    expect(main.querySelector(":scope > .dot")?.getAttribute("aria-label")).toBe("Idle");
  });

  it("names a row in a box in its place, its main part a div then; the box typed in and ended through the page", () => {
    let value = "Parser";
    const host = hostOf({
      renaming: () => ({ value, placeholder: "Name this agent", label: "This agent's name" }),
      nameTyped: (v: string) => void (value = v),
    });
    const aside = draw(home, host, viewOf({ renaming: { g: "g", c: "a1" } }));
    const box = aside.querySelector<HTMLInputElement>(
      'div.agent.renaming[data-key="g/a1"] > div.a-main input.name-box',
    )!;
    expect(box.value).toBe("Parser");
    fireEvent.input(box, { target: { value: "Lexer" } });
    expect(value).toBe("Lexer");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(calls(host).endRename).toHaveBeenCalledWith(true);
  });

  it("folds a box's closed agents under a line, and opens them", () => {
    const shut = actor("g", "s", { status: "closed" });
    const host = hostOf();
    const aside = draw({ gatherers: [gatherer("g", [a1, shut])] }, host);
    const fold = aside.querySelector<HTMLElement>(".fold-line")!;
    expect(fold.textContent).toBe("▸ 1 closed");
    expect(aside.querySelector('[data-key="g/s"]')).toBeNull();
    fireEvent.click(fold);
    expect(calls(host).toggleFold).toHaveBeenCalledWith("Closed", "top");
    draw(
      { gatherers: [gatherer("g", [a1, shut])] },
      host,
      viewOf({ foldOpen: { Closed: new Set(["top"]), Saved: new Set() } }),
    );
    expect(aside.querySelector(".fold-line")?.textContent).toBe("▾ 1 closed");
    expect(aside.querySelector('[data-key="g/s"]')).not.toBeNull();
  });

  it("lists a closed line's newest, its Show more at their foot", () => {
    const many = Array.from({ length: 22 }, (_, i) => actor("g", `c${i}`, { status: "closed", last: 1000 - i }));
    const host = hostOf();
    const aside = draw(
      { gatherers: [gatherer("g", [a1, ...many])] },
      host,
      viewOf({ foldOpen: { Closed: new Set(["top"]), Saved: new Set() } }),
    );
    expect(aside.querySelector(".fold-line")?.textContent).toBe("▾ 22 closed");
    expect(aside.querySelectorAll('.agent[data-key^="g/c"]')).toHaveLength(20);
    const more = aside.querySelector<HTMLElement>(".fold-more")!;
    expect(more.textContent).toBe("Show 2 more of 2");
    fireEvent.click(more);
    expect(calls(host).foldMore).toHaveBeenCalledWith("top");
  });
});
