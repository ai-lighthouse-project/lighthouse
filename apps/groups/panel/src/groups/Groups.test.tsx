// Groups: Manage groups' rows (model/rows.ts: step 35, the groups alone, no place in the list), the words a merge says first
// (model/words.ts), and Manage groups drawn -- a merge asked first, made through tree.regroup's `from_group` and
// followed by the page; a new group and a group's title named in place; Esc closing the box being named or the question
// on top before the panel.
import { listFrom } from "@lighthouse/ui/home/list";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { CTX } from "./ctx";
import { Groups } from "./Manage";
import { buildManage } from "./model/rows";
import * as W from "./model/words";
import { closeGroups, openGroups } from "./groups";
import { useGroups } from "./store";
import { actor, gatherer, homeOf, playHost } from "./testing";

const lab = gatherer("lab", [actor("l1", { name: { text: "Lab one", by: "user" } })]);
const demo = gatherer("demo", [
  actor("d1", { name: { text: "Parser", by: "user" } }),
  actor("d2", { status: "closed" }),
  actor("crew", { role: "coordinator" }),
]);
const lone = gatherer("self:z1", [actor("z1")], { alone: true });
const HOME = homeOf({
  gatherers: [demo, lab, lone],
  ...listFrom({ tree: { folders: [{ id: 5, parent: null, name: "Work", group: "demo" }], filed: { d1: 5, l1: 5 } } }),
});

afterEach(() => {
  act(() => closeGroups());
  useGroups.setState({ move: null, naming: null, folded: new Set() });
  cleanup();
});
const flush = () => act(async () => {});
const row = (text: string) =>
  [...document.querySelectorAll(".mg-dialog .mg-row")].find((r) =>
    r.querySelector(".mg-name")?.textContent?.includes(text),
  )!;
const question = () => document.querySelector("dialog.mv-dialog");
const mergeInto = (from: string, to: string) =>
  fireEvent.change(row(from).querySelector("select.mg-merge")!, { target: { value: to } });

describe("Manage groups' rows", () => {
  it("lists each group by its title -- not one on its own -- its counts, a new one's box first; no place in the list", () => {
    playHost(HOME, {}, { lab: [{ id: "n1" } as never] });
    const rows = buildManage(CTX, { naming: null });
    expect(rows.map((r) => (r.kind === "group" ? [r.title, r.says] : [r.kind]))).toEqual([
      ["demo", "2 agents"], // its coordinator agent not counted
      ["lab", "1 agent · 1 app"],
    ]);
    const naming = buildManage(CTX, { naming: { g: null } });
    expect(naming.map((r) => r.key)).toEqual(["naming", "g:demo", "g:lab"]);
    const renaming = buildManage(CTX, { naming: { g: "lab", rename: "lab" } });
    expect(renaming.map((r) => r.kind === "group" && r.renaming)).toEqual([false, true]);
  });
});

describe("what a merge says first", () => {
  const a1 = actor("a1", { name: { text: "Parser", by: "user" } }),
    a2 = actor("a2", { name: { text: "Lexer", by: "user" }, status: "running", running: true });
  const home = homeOf({
    gatherers: [gatherer("g", [a1, a2]), gatherer("lab", [actor("b1")], { title: "Lab" })],
    ...listFrom({ tree: { folders: [{ id: 3, parent: null, name: "Work" }], filed: {} } }),
  });
  const w = (): W.Words => ({ ctx: CTX, label: (x) => (x === "browser" ? "Browser" : x) });
  it("the group removed, who joins whom from their next call, who rebuilds now, the apps; nothing moves in the list", () => {
    playHost(home);
    const [g, lab] = home.gatherers;
    expect(W.mergeIntoLines(w(), g, lab, { apps: [{ id: "i", app: "browser" }] })).toEqual([
      "g will be removed. Its 2 agents and 1 app join Lab and share context with its 1 agent from their next call.",
      "1 of them is working now and will rebuild its context at the next call. The others rebuild when they next run.",
      "The app Browser goes with them.",
      "Nothing moves in the list: each agent and app stays where it is filed.",
      "Its agents' history stays as it is.",
    ]);
  });
  it("says the folders that start new agents in the group start them in the other from now on", () => {
    const set = homeOf({
      gatherers: [gatherer("g", [a1]), gatherer("lab", [actor("b1")], { title: "Lab" })],
      ...listFrom({
        tree: {
          folders: [
            { id: 3, parent: null, name: "Work", group: "g" },
            { id: 4, parent: 3, name: "notes", group: "g" },
            { id: 5, parent: null, name: "Other", group: "lab" },
          ],
          filed: {},
        },
      }),
    });
    playHost(set);
    const [g, lab] = set.gatherers;
    const lines = W.mergeIntoLines(w(), g, lab, { apps: [] });
    expect(lines[lines.indexOf("Nothing moves in the list: each agent and app stays where it is filed.") + 1]).toBe(
      "The folders notes and Work start new agents in Lab from now on.",
    );
    expect(W.settingsLine(w(), lab, g)).toBe("The folder Other starts new agents in g from now on.");
    playHost(home);
    expect(W.settingsLine(w(), home.gatherers[0], home.gatherers[1])).toBeNull(); // none set: nothing said
  });
  it("says the list's top starts in the other group when the start group is merged", () => {
    const started = homeOf({
      gatherers: [gatherer("g", [a1]), gatherer("lab", [actor("b1")], { title: "Lab" })],
      start_group: "g",
    });
    playHost(started);
    const [g, lab] = started.gatherers;
    expect(W.mergeIntoLines(w(), g, lab, { apps: [] })).toContain(
      "New agents from the list's top start in Lab from now on.",
    );
    expect(W.mergeIntoLines(w(), lab, g, { apps: [] }).join(" ")).not.toContain("list's top");
  });
  it("names those moving when they are more than one", () => {
    playHost(home);
    expect(W.moveNames(home.gatherers[0], ["a1"])).toBeNull();
    expect(W.moveNames(home.gatherers[0], ["a1", "a2"])).toEqual({ shown: ["Parser", "Lexer"], more: 0 });
  });
});

describe("Manage groups", () => {
  it("draws a row for each group and its counts, and follows the home as it changes", () => {
    const p = playHost(HOME);
    render(<Groups />);
    act(() => openGroups());
    const panel = document.querySelector("dialog.mg-dialog")!;
    expect(panel.querySelector("h3")?.textContent).toBe("Manage groups");
    expect([...panel.querySelectorAll(".mg-groups .mg-row b")].map((b) => b.textContent)).toEqual(["demo", "lab"]);
    expect(row("lab").querySelector(".mg-where")).toBeNull(); // (step 35: a group has no place in the list)
    expect([...row("demo").querySelectorAll("select.mg-merge option")].map((o) => o.textContent)).toEqual([
      "Merge into…",
      "lab",
    ]);
    expect(panel.querySelector(".mg-switch, .mg-fold, [draggable]")).toBeNull(); // no tree, no switches, no drags
    act(() => p.setHome({ ...HOME, gatherers: [demo, { ...lab, title: "The lab" }, lone] }));
    expect(row("The lab")).toBeTruthy();
  });

  it("(step 35) its folders: the list's top's group, read only; each folder's setting and what it could put in a group", () => {
    playHost(HOME);
    render(<Groups />);
    act(() => openGroups());
    const part = document.querySelector<HTMLElement>(".mg-folders-part")!;
    const rows = [...part.querySelectorAll<HTMLElement>(".mg-row")];
    expect(rows.map((r) => r.querySelector("b")!.textContent)).toEqual(["The list's top", "Work"]);
    expect(rows[0].querySelector(".mg-n")!.textContent).toBe("starts in default");
    expect(rows[0].querySelector("select")).toBeNull(); // (the home's start group: set in Settings)
    const setting = rows[1].querySelector<HTMLSelectElement>("select.mg-setting")!;
    expect(setting.value).toBe("demo");
    expect([...setting.options].map((o) => o.textContent)).toEqual([
      "Its parent's (default)",
      "demo",
      "lab",
      "On its own",
    ]);
    // each group something in it would move into: lab's Lab one into demo, demo's Parser into lab
    expect([...rows[1].querySelectorAll("select.mg-put option")].map((o) => o.textContent)).toEqual([
      "Put everything in it in…",
      "demo",
      "lab",
    ]);
  });

  it("(step 35) a folder's setting changed at once (tree.set_group), moving no one; its parent's again with none", async () => {
    const p = playHost(HOME);
    render(<Groups />);
    act(() => openGroups());
    const setting = () => row("Work").querySelector<HTMLSelectElement>("select.mg-setting")!;
    fireEvent.change(setting(), { target: { value: "lab" } });
    await flush();
    expect(p.made).toEqual([{ call: "tree.set_group", args: ["folder:5", { group: "lab" }] }]);
    expect(p.said).toEqual(["What starts in Work goes into lab"]);
    expect(question()).toBeNull(); // (no one moves: nothing asked)
    fireEvent.change(setting(), { target: { value: "" } });
    await flush();
    expect(p.made.at(-1)).toEqual({ call: "tree.set_group", args: ["folder:5", { group: "" }] });
    expect(p.said.at(-1)).toBe("What starts in Work goes into default");
  });

  it("(step 35) everything in a folder put in a group: its plan asked, the question, then the move; the page follows", async () => {
    const p = playHost(HOME, {
      "tree.set_group": (_node: unknown, o: { plan?: boolean }) =>
        o.plan ? { plans: [{ from: "demo", to: "lab", actors: ["d1"] }] } : { set: {}, moved: ["d1"] },
    });
    render(<Groups />);
    act(() => openGroups());
    fireEvent.change(row("Work").querySelector("select.mg-put")!, { target: { value: "lab" } });
    await flush();
    expect(p.made).toEqual([{ call: "tree.set_group", args: ["folder:5", { group: "lab", move: true, plan: true }] }]);
    expect(question()?.querySelector("h3")?.textContent).toBe("Put everything in Work in lab?");
    const lines = [...question()!.querySelectorAll(".mv-line")].map((l) => l.textContent);
    expect(lines).toEqual([
      "Its 1 agent (from demo) joins lab and shares context with its 1 agent from its next call; its context is rebuilt then.",
      "Nothing moves in the list: each agent and app stays where it is filed.",
      "What starts in Work goes into lab from now on.",
    ]);
    const go = question()!.querySelector<HTMLButtonElement>("button[type=submit]")!;
    expect(go.textContent).toBe("Put them in lab");
    fireEvent.submit(question()!.querySelector("form")!);
    await flush();
    expect(p.made.at(-1)).toEqual({ call: "tree.set_group", args: ["folder:5", { group: "lab", move: true }] });
    expect(p.follows).toEqual([{ to: "lab", actors: ["d1"], apps: [] }]);
    expect(p.said).toEqual(["Everything in Work is in lab"]);
    expect(question()).toBeNull();
  });

  it("asks before a merge, its plan worked out first, then merges through tree.regroup and the page follows", async () => {
    const p = playHost(HOME, {
      "tree.regroup": (_to: unknown, o: { plan?: boolean }) =>
        o.plan
          ? { merge: { from: "lab", to: "demo", apps: [] } }
          : { merged: { actors: ["l1"], apps: [], joined: {} } },
    });
    render(<Groups />);
    act(() => openGroups());
    mergeInto("lab", "demo");
    await flush();
    expect(p.made).toEqual([{ call: "tree.regroup", args: ["demo", { from_group: "lab", plan: true }] }]);
    expect(question()?.querySelector("h3")?.textContent).toBe("Merge lab into demo?");
    const lines = [...question()!.querySelectorAll(".mv-line")].map((l) => l.textContent);
    expect(lines[0]).toBe(
      "lab will be removed. Its 1 agent joins demo and shares context with its 2 agents from its next call.",
    );
    expect(lines).toContain("Nothing moves in the list: each agent and app stays where it is filed.");
    expect(lines).toContain("Its agents' history stays as it is.");
    const go = question()!.querySelector<HTMLButtonElement>("button[type=submit]")!;
    expect(go.textContent).toBe("Merge");
    expect(document.activeElement).toBe(go); // its button in focus, once there is one
    fireEvent.submit(question()!.querySelector("form")!);
    await flush();
    expect(p.made.at(-1)).toEqual({ call: "tree.regroup", args: ["demo", { from_group: "lab" }] });
    expect(p.follows).toEqual([{ group: "lab", to: "demo", actors: ["l1"], apps: [], joined: {} }]);
    expect(p.said).toEqual(["lab is merged into demo"]);
    expect(question()).toBeNull();
    expect(document.querySelector("dialog.mg-dialog")).toBeTruthy(); // over the panel, which stays
  });

  it("a refusal said in the question, its button there to press again; a plan refused says why", async () => {
    const p = playHost(HOME, {
      "tree.regroup": (_to: unknown, o: { plan?: boolean }) => {
        if (o.plan) return { merge: { from: "demo", to: "lab", apps: [] } };
        throw new Error("not on the home's one database");
      },
    });
    render(<Groups />);
    act(() => openGroups());
    mergeInto("demo", "lab");
    await flush();
    fireEvent.submit(question()!.querySelector("form")!);
    await flush();
    expect(question()?.querySelector(".mv-note")?.textContent).toBe("Not merged: not on the home's one database");
    expect(question()?.querySelector("button[type=submit]")).toBeTruthy();
    expect(p.follows).toEqual([]);
    act(() => useGroups.setState({ move: null }));
    playHost(HOME, {
      "tree.regroup": () => {
        throw new Error("no such group");
      },
    });
    mergeInto("demo", "lab");
    await flush();
    expect(question()?.querySelector(".mv-note")?.textContent).toBe("Can't merge: no such group");
    expect(question()?.querySelector("button[type=submit]")).toBeNull();
  });

  it("renames a group in its row: Enter keeps the title (tree.rename); its own name drops it; one taken refused", async () => {
    const p = playHost(HOME);
    render(<Groups />);
    act(() => openGroups());
    fireEvent.click(row("lab").querySelector("button.rename")!);
    const box = document.querySelector<HTMLInputElement>(".mg-input")!;
    expect(document.activeElement).toBe(box);
    expect(box.value).toBe("lab");
    fireEvent.input(box, { target: { value: "Demo" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(p.said).toEqual(['A group called "demo" is already there']);
    expect(p.made).toEqual([]);
    fireEvent.click(row("lab").querySelector("button.rename")!);
    const again = document.querySelector<HTMLInputElement>(".mg-input")!;
    fireEvent.input(again, { target: { value: "The lab" } });
    fireEvent.keyDown(again, { key: "Enter" });
    await flush();
    expect(p.made).toEqual([{ call: "tree.rename", args: ["group:lab", "The lab"] }]);
  });

  it("names a new group at its head: Enter makes it through tree.make; Esc closes the box, not the panel", async () => {
    const p = playHost(HOME, { "tree.make": { made: "group:Ideas" } });
    render(<Groups />);
    act(() => openGroups());
    fireEvent.click(document.querySelector(".mg-new")!);
    const box = document.querySelector<HTMLInputElement>(".mg-input")!;
    expect(box.placeholder).toBe("Group name");
    fireEvent.keyDown(box, { key: "Escape" });
    expect(document.querySelector(".mg-input")).toBeNull();
    expect(p.closed).toBe(0);
    fireEvent.click(document.querySelector(".mg-new")!);
    const top = document.querySelector<HTMLInputElement>(".mg-input")!;
    fireEvent.input(top, { target: { value: "Ideas" } });
    fireEvent.keyDown(top, { key: "Enter" });
    await flush();
    expect(p.made).toEqual([{ call: "tree.make", args: ["Ideas", { kind: "group" }] }]);
    expect(p.said.at(-1)).toBe("Made the group Ideas");
  });

  it("Esc: the question on top closed first, then the panel -- by its host; while a change is under way, neither", async () => {
    let done: (v: unknown) => void = () => {};
    const p = playHost(HOME, {
      "tree.regroup": (_to: unknown, o: { plan?: boolean }) =>
        o.plan ? { merge: { from: "lab", to: "demo", apps: [] } } : new Promise((r) => (done = r)),
    });
    render(<Groups />);
    act(() => openGroups());
    mergeInto("lab", "demo");
    await flush();
    fireEvent.keyDown(question()!, { key: "Escape" });
    expect(question()).toBeNull();
    expect(p.closed).toBe(0);
    mergeInto("lab", "demo");
    await flush();
    fireEvent.submit(question()!.querySelector("form")!);
    fireEvent.keyDown(question()!, { key: "Escape" });
    expect(question()).toBeTruthy(); // under way: kept
    await act(async () => done({ merged: { actors: [], apps: [] } }));
    expect(question()).toBeNull();
    fireEvent.keyDown(document.querySelector("dialog.mg-dialog")!, { key: "Escape" });
    expect(p.closed).toBe(1);
  });
});
