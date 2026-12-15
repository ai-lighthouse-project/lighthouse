// The Details panel drawn by its mount (mount.tsx), as the page draws it for an actor: its parts, the chips and items of
// the context, a read picked on the size chart; and its parts as nodes, for the reader's own views.
import { act, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { queryClient } from "../core/api/query";
import {
  actorOf,
  buildOf,
  gathererOf,
  contextOf,
  fakeGalaxia,
  harnessInfoOf,
  homeOf,
  itemOf,
  readOf,
  sessionOf,
  usageOf,
} from "../core/api/testing";
import { useShown } from "../core/model/items";
import { key } from "../core/model/keys";
import { contextItemNode, detailsShown, drawDetails, typeChipsNode } from "./mount";
import { contextKey, usePicked } from "./store";
import type { Agent, AgentOwn, Context, DetailsFeed, DetailsHost, Read } from "./types";

const ACTOR = key("demo", "c1");

const read = (read_id: number, at: number): Read => ({ ...readOf(read_id, { at }), counted_tokens: 1000 * read_id });

const agent = (): Agent => ({
  gatherer: "demo",
  channel: "c1",
  harness: "claude",
  reads: [read(1, 100), read(2, 200)],
  pending: [],
  typed: [],
  after_read: [],
  usage: usageOf({
    entries: [{ group: "Recent history", name: "user_message", tokens: 30, items: 2 }],
    tokens: 30,
    calls: 2,
  }),
  tasks: [],
  builds: [buildOf(1, { status: "failed", started: 10, finished: 20, error: "no model", reason: "asked" })],
  checks: [],
  rebuilds: 0,
  llm: { by_purpose: [], total: { calls: 0, tokens_in: 0, tokens_out: 0, errors: 0, cost: 0, unpriced: 0 }, calls: [] },
  llm_attributed_by_time: 0,
});

const context = (read_id: number, text: string): Context =>
  contextOf(read_id, {
    at: 100 * read_id,
    tokens: 30,
    items: [
      itemOf({ group: "Recent history", name: "user_message", tokens: 10, row_id: 1, text }),
      itemOf({ group: "Recent history", name: "tool_call", tokens: 20, row_id: 2, text: "ls" }),
    ],
  });

const feed = (over: Partial<DetailsFeed> = {}): DetailsFeed => ({
  key: ACTOR,
  info: actorOf("c1", { harness: "claude", cwd: "/w" }),
  agent: agent(),
  home: homeOf({ harness_info: { claude: harnessInfoOf({ label: "Claude Code", runs: true }) } }),
  snapshot: false,
  views: [{ id: "messages", name: "Messages", description: "One row each." }],
  current: "files",
  now: 1000,
  ...over,
});

function drawn(f: DetailsFeed = feed(), showView = vi.fn()) {
  queryClient.setQueryData(contextKey("demo", 2), context(2, "the latest"));
  detailsShown([f.key]);
  const node = drawDetails(f, { showView });
  document.body.append(node);
  return { node, showView };
}

afterEach(() => {
  document.body.replaceChildren();
  queryClient.clear();
  usePicked.setState({ picks: {} });
  useShown.setState({ types: new Set(["user_message", "agent_message", "gatherer"]) });
  vi.unstubAllGlobals();
});

describe("the Details panel", () => {
  it("is one panel: the other views, the facts, then the agent, its context and the Gatherer's work", () => {
    const { node, showView } = drawn();
    expect(node.matches("aside.drawer[role=complementary][aria-label=Details]")).toBe(true);
    expect(node.querySelector(".drawer-head h2")!.textContent).toBe("Details");
    expect([...node.querySelectorAll(".drawer-part > h4")].map((h) => h.firstChild!.textContent)).toEqual([
      "Agent",
      "Context",
      "Gatherer",
    ]);
    expect([...node.querySelectorAll(".facts dt")].map((d) => d.textContent)).toEqual([
      "Gatherer",
      "Channel",
      "Directory",
      "Chat",
    ]);
    // its harness in the agent's own section, at the top -- not again among the facts
    expect(node.querySelector(".drawer-body")!.firstElementChild!.matches("section.agent-own")).toBe(true);
    expect(node.querySelector(".agent-own .own-row.harness")!.textContent).toBe("HarnessClaude Code");
    expect(node.querySelector(".facts")!.textContent).not.toContain("Claude Code");
    fireEvent.click(node.querySelector(".more-views button")!);
    expect(showView).toHaveBeenCalledWith("messages");
    expect(node.querySelector("#details-gatherer .desc-cell")!.textContent).toBe("no model");
  });

  it("lists what the agent made for the user to look at, after its facts; none, no part", () => {
    const page = {
      kind: "page",
      key: "b680b2ae",
      title: "Platform file map",
      action: "changed",
      version: "v2",
      show: { url: "https://claude.ai/artifact/PY6pvhQbA3y95JFVp1rkod" },
      at: 900,
      row: 12,
      n: 3,
    };
    const { node } = drawn(feed({ artifacts: [page] }));
    expect([...node.querySelectorAll(".drawer-part > h4")].map((h) => h.firstChild!.textContent)).toEqual([
      "Artifacts",
      "Agent",
      "Context",
      "Gatherer",
    ]);
    const card = node.querySelector<HTMLAnchorElement>("#details-artifacts .art-list a.art-card")!;
    expect(card.getAttribute("href")).toBe(page.show.url);
    expect(card.textContent).toBe("Page · UpdatedPlatform file map");
    document.body.replaceChildren();
    expect(drawn(feed({ artifacts: [] })).node.querySelector("#details-artifacts")).toBeNull();
  });

  it("says why there is nothing to show for an agent with no calls", () => {
    const { node } = drawn(feed({ agent: { error: "no database for gatherer 'demo'" } }));
    expect(node.querySelector(".empty")!.textContent).toBe("no database for gatherer 'demo'");
    expect(drawn(feed({ agent: null })).node.querySelector(".empty")!.textContent).toBe("No data for this agent.");
  });

  it("lists the latest context's items the types shown let through, and the chips change them", () => {
    const { node } = drawn();
    expect(node.querySelector("#details-context h3")!.textContent).toBe("Context right now");
    const names = () => [...node.querySelectorAll(".ctx details.item .kind")].map((n) => n.textContent);
    expect(names()).toEqual(["user_message"]);
    const chip = [...node.querySelectorAll<HTMLButtonElement>(".filters .chip")].find((b) =>
      b.textContent!.startsWith("Tool call"),
    )!;
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(chip);
    expect(names()).toEqual(["user_message", "tool_call"]);
    expect(chip.getAttribute("aria-pressed")).toBe("true");
  });

  it("shows an item's whole text once it is opened, and keeps it open as the panel is drawn again", async () => {
    const { node } = drawn();
    const row = node.querySelector<HTMLDetailsElement>(".ctx details.item")!;
    expect(row.querySelector("pre")).toBeNull();
    row.open = true;
    fireEvent(row, new Event("toggle"));
    await waitFor(() => expect(row.querySelector("pre")!.textContent).toBe("the latest"));
    drawDetails(feed(), { showView: vi.fn() });
    expect(node.querySelector(".ctx details.item")).toBe(row);
    expect(row.open).toBe(true);
  });

  it("shows the context of a read picked on the size chart, fetched first, and goes back to the latest", async () => {
    const fake = fakeGalaxia({ answers: { "agents.context": () => context(1, "the first") } });
    const { node } = drawn();
    await act(async () => {
      fireEvent.click(node.querySelector("#size-chart rect")!); // the nearest read: the first, in a box with no size
    });
    await waitFor(() => expect(node.querySelector("#details-context h3")!.textContent).toBe("Context at read 1"));
    expect(fake.made("agents.context")).toEqual([{ read: 1, group: "demo" }]);
    expect(node.querySelector(".ctx details.item .preview")!.textContent).toBe("the first");
    await act(async () => {
      fireEvent.click(node.querySelector(".card-title button")!);
    });
    await waitFor(() => expect(node.querySelector("#details-context h3")!.textContent).toBe("Context right now"));
    // another actor shown in its place: the pick let go of
    usePicked.getState().pick(ACTOR, 1);
    detailsShown([key("demo", "c2")]);
    expect(usePicked.getState().picks).toEqual({});
  });
});

describe("the agent's own section (step 25.4)", () => {
  const LOCAL_MACHINE = {
    name: "local",
    reach: [],
    home: "/h",
    state: "reachable",
    since: null,
    why: null,
    there: "/h",
  };
  const machines = [
    LOCAL_MACHINE,
    { name: "box", reach: ["sh"], home: "~/.g", state: "reachable", since: null, why: null, there: "/r/.g" },
    { name: "vm", reach: ["ssh"], home: "~/.g", state: "unreachable", since: 900, why: "its link ended", there: null },
  ];
  const own = (over: Partial<AgentOwn> = {}): AgentOwn => ({
    executor: { id: "x1", machine: "local", folder: "/Users/me/work/parser", via: "own" },
    machines,
    apps: [],
    ...over,
  });
  const ownFeed = (o: AgentOwn | null, runsOn: string | null = null) =>
    feed({
      own: o,
      info: actorOf("c1", {
        harness: "claude",
        cwd: "/Users/me/work/parser",
        ...(runsOn ? { session: sessionOf({ machine: runsOn }) } : {}),
      }),
      home: homeOf({
        home_dir: "/Users/me",
        harness_info: { claude: harnessInfoOf({ label: "Claude Code", runs: true }) },
      }),
    });
  const drawnOwn = (o: AgentOwn | null, host: Partial<DetailsHost> = {}, runsOn: string | null = null) => {
    const f = ownFeed(o, runsOn);
    detailsShown([f.key]);
    const node = drawDetails(f, { showView: vi.fn(), ...host });
    document.body.append(node);
    return node;
  };
  const section = (node: HTMLElement) => node.querySelector<HTMLElement>(".agent-own")!;

  it("shows its harness, where it runs, and its executor: the instance (34c), the folder there (as ~/...), Change...", () => {
    const node = drawnOwn(own(), { moveExecutor: vi.fn() });
    const rows = [...section(node).querySelectorAll(".own-row")];
    expect(rows.map((r) => r.querySelector(".nm")!.textContent)).toEqual([
      "Claude Code",
      "This Lighthouse", // (32.3d1: its row's `machine` none, the home's)
      "Its commands on This Lighthouse · ~/work/parser",
    ]);
    expect(rows[1].querySelector(".lbl")!.textContent).toBe("Runs on");
    expect(rows[2].getAttribute("title")).toContain("/Users/me/work/parser");
    expect(rows[2].querySelector("button.change")!.textContent).toBe("Change…");
    expect(section(node).querySelector(".executor-box")).toBeNull(); // (the picker shut till asked)
  });

  it("says another machine's folder as it is there, cut at its start when long, and what is wrong with reaching it", () => {
    const long = "~/projects/clients/acme/2026/parser-rewrite";
    const node = drawnOwn(own({ executor: { id: "x2", machine: "vm", folder: long, via: "own" } }), {
      moveExecutor: vi.fn(),
    });
    const row = section(node).querySelector(".own-row.exec")!;
    expect(row.querySelector(".nm")!.textContent).toBe(`Its commands on vm · …${long.slice(-39)}`);
    expect(row.querySelector(".trouble")!.textContent).toMatch(/^unreachable since /);
    expect(row.getAttribute("title")).toContain(long);
  });

  it("says where an agent with no executor of its own runs its commands, and whose that is; Change... (25.5)", async () => {
    const said = { local: "not its own yet", task: "its task's" };
    for (const via of ["local", "task"] as const) {
      const moveExecutor = vi.fn(() => Promise.resolve());
      const node = drawnOwn(own({ executor: { id: null, machine: "local", folder: "/Users/me/work/parser", via } }), {
        moveExecutor,
      });
      const row = section(node).querySelector<HTMLElement>(".own-row.exec")!;
      expect(row.querySelector(".nm")!.textContent).toBe("Its commands on This Lighthouse · ~/work/parser");
      expect(row.querySelector(".via")!.textContent).toBe(said[via]);
      expect(row.dataset.via).toBe(via);
      expect(row.getAttribute("title")).toContain("Change... gives it its own");
      // Change...: its own asked for, where it runs now offered first
      fireEvent.click(row.querySelector("button.change")!);
      const box = section(node).querySelector<HTMLElement>(".executor-box")!;
      expect(box.querySelector("input")!.value).toBe("/Users/me/work/parser");
      fireEvent.keyDown(box.querySelector("input")!, { key: "Enter" });
      expect(moveExecutor).toHaveBeenCalledWith("local", "/Users/me/work/parser");
      await act(async () => {}); // (the move made: the picker shut, before the next agent's)
      expect(section(node).querySelector(".executor-box")).toBeNull();
      node.remove();
    }
    // its own: no word of whose
    expect(section(drawnOwn(own())).querySelector(".own-row.exec .via")).toBeNull();
    expect(section(drawnOwn(null)).querySelectorAll(".own-row")).toHaveLength(2); // (the page said none: harness, where)
  });

  it("(32.3d1) says the client an agent runs on, and what is wrong with reaching it", () => {
    const node = drawnOwn(own({ executor: { id: "x1", machine: "box", folder: "/r/parser", via: "own" } }), {}, "box");
    const row = section(node).querySelector<HTMLElement>(".own-row.runs-on")!;
    expect(row.querySelector(".nm")!.textContent).toBe("box");
    expect(row.dataset.machine).toBe("box");
    expect(row.getAttribute("title")).toContain("run on box, a client of this Lighthouse");
    expect(row.querySelector(".trouble")).toBeNull();
    node.remove();
    const far = section(drawnOwn(own(), {}, "vm")).querySelector<HTMLElement>(".own-row.runs-on")!;
    expect(far.querySelector(".nm")!.textContent).toBe("vm");
    expect(far.querySelector(".trouble")!.textContent).toMatch(/^unreachable since/); // (as the executor row says it)
  });

  it("(step 43, I3) says the other Lighthouse instance of this server an agent runs on, and that it isn't running", () => {
    const drawnOn = (up: boolean | null) => {
      const f = ownFeed(own());
      const g = { ...f, info: { ...f.info, instance: { name: "b", home: "/h/b", up } } };
      detailsShown([g.key]);
      const node = drawDetails(g, { showView: vi.fn() });
      document.body.append(node);
      return node;
    };
    const node = drawnOn(true);
    const row = section(node).querySelector<HTMLElement>(".own-row.runs-on")!;
    expect(row.className).toBe("own-row runs-on peer");
    expect(row.querySelector(".nm")!.textContent).toBe("b");
    expect(row.dataset.instance).toBe("b");
    expect(row.getAttribute("title")).toBe(
      "Its harness, its terminal and its relay run on b, another Lighthouse of this server (/h/b): only b drives it",
    );
    expect(row.querySelector(".trouble")).toBeNull();
    node.remove();
    const down = section(drawnOn(false)).querySelector<HTMLElement>(".own-row.runs-on")!;
    expect(down.querySelector(".trouble")!.textContent).toBe("not running");
  });

  it("Change... opens the picker: a move asked of the host, the picker shut once it is made", async () => {
    let moved: (v?: unknown) => void = () => {};
    const moveExecutor = vi.fn(() => new Promise((ok) => (moved = ok)));
    const node = drawnOwn(own(), { moveExecutor });
    fireEvent.click(section(node).querySelector("button.change")!);
    const box = section(node).querySelector<HTMLElement>(".executor-box")!;
    expect(box.querySelector(".head")!.textContent).toBe(
      "Where this agent runs its commands · now This Lighthouse · ~/work/parser",
    );
    const radios = [...box.querySelectorAll<HTMLButtonElement>("[role=radio]")];
    expect(radios.map((r) => r.textContent)).toEqual([
      "This Lighthousenow",
      "box · a backend-only client",
      expect.stringMatching(/^vm · a backend-only clientunreachable since/),
    ]);
    const folder = box.querySelector<HTMLInputElement>("input")!;
    expect(folder.value).toBe("/Users/me/work/parser");
    expect(document.activeElement).toBe(folder); // (its keys as it opens)
    fireEvent.click(radios[1]);
    expect(folder.value).toBe("~/parser"); // its folder's name under that machine's home
    fireEvent.change(folder, { target: { value: "~/src/parser" } });
    fireEvent.keyDown(folder, { key: "Enter" });
    expect(moveExecutor).toHaveBeenCalledWith("box", "~/src/parser");
    expect(box.querySelector<HTMLButtonElement>("button.move")!.textContent).toBe("Moving…");
    await act(async () => moved());
    expect(section(node).querySelector(".executor-box")).toBeNull();
  });

  it("a refusal is said in the picker, which stays; Esc shuts it", async () => {
    const moveExecutor = vi.fn(() => Promise.reject(new Error("Executor: machine vm is unreachable")));
    const node = drawnOwn(own(), { moveExecutor });
    fireEvent.click(section(node).querySelector("button.change")!);
    const box = () => section(node).querySelector<HTMLElement>(".executor-box");
    fireEvent.click(box()!.querySelectorAll<HTMLButtonElement>("[role=radio]")[2]);
    await act(async () => {
      fireEvent.click(box()!.querySelector("button.move")!);
    });
    expect(moveExecutor).toHaveBeenCalledWith("vm", "~/parser");
    expect(box()!.querySelector(".err")!.textContent).toBe("Executor: machine vm is unreachable");
    expect(box()!.querySelector<HTMLButtonElement>("button.move")!.disabled).toBe(false);
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    act(() => void box()!.querySelector("input")!.dispatchEvent(esc));
    expect(esc.defaultPrevented).toBe(true); // (the picker shut, not Details)
    expect(box()).toBeNull();
  });

  // (step 35) its group: the row, Change…'s choices each saying what changes and when, asked once, then the host's
  // regroup; a refusal said in the box, which stays; none for a coordinator agent, nor in a snapshot
  const groupsHome = () =>
    homeOf({
      gatherers: [
        gathererOf("demo", {
          title: "Demo",
          agents: [
            actorOf("c1"),
            actorOf("c2"),
            actorOf("c3", { status: "closed" }),
            actorOf("k1", { role: "coordinator" }),
          ],
        } as never),
        gathererOf("lab", { agents: [actorOf("l1"), actorOf("l2")] }),
        gathererOf("self:s1", { alone: true, agents: [actorOf("s1")] }),
      ],
    });
  const drawnGroup = (host: Partial<DetailsHost> = {}, over: Partial<DetailsFeed> = {}) => {
    const f = feed({ home: groupsHome(), info: actorOf("c1", { name: { text: "Parser" } as never }), ...over });
    detailsShown([f.key]);
    const node = drawDetails(f, { showView: vi.fn(), ...host });
    document.body.append(node);
    return node;
  };
  const groupRow = (node: HTMLElement) => node.querySelector<HTMLElement>(".agent-own .own-row.group");

  it("(step 35) says its group and who else is in it; Change… lists the others and on its own, each saying what changes", () => {
    const node = drawnGroup({ regroup: vi.fn() });
    const row = groupRow(node)!;
    expect(row.querySelector(".lbl")!.textContent).toBe("Group");
    expect(row.querySelector(".nm")!.textContent).toBe("Demo");
    expect(row.querySelector(".via")!.textContent).toBe("with 1 agent"); // (c2: not itself, the closed, the coordinator)
    fireEvent.click(row.querySelector("button.change")!);
    const box = node.querySelector<HTMLElement>(".group-box")!;
    const choices = [...box.querySelectorAll<HTMLButtonElement>("button[data-to]")];
    expect(choices.map((b) => b.dataset.to)).toEqual(["lab", "self:"]);
    expect(choices.map((b) => b.textContent)).toEqual(["lab2 agents", "On its ownno one"]);
    expect(choices[0].title).toBe(
      "It shares context with lab's 2 agents, no longer Demo's, from its next call: its context is rebuilt then. " +
        "It stays where it is filed in the list.",
    );
    expect(choices[1].title).toMatch(/^It shares context with no one from its next call/);
    fireEvent.click(row.querySelector("button.change")!); // pressed again: shut (the panel keeps its state by its key)
    expect(node.querySelector(".group-box")).toBeNull();
  });

  it("(step 35) a pick asks once, then the host regroups it; Cancel goes back to the choices", async () => {
    let done: (v?: unknown) => void = () => {};
    const regroup = vi.fn(() => new Promise((ok) => (done = ok)));
    const node = drawnGroup({ regroup });
    fireEvent.click(groupRow(node)!.querySelector("button.change")!);
    const box = () => node.querySelector<HTMLElement>(".group-box");
    fireEvent.click(box()!.querySelector('button[data-to="lab"]')!);
    expect(box()!.querySelector(".head")!.textContent).toBe("Put Parser in lab?");
    expect(box()!.querySelector(".said")!.textContent).toMatch(/^It shares context with lab's 2 agents/);
    expect(regroup).not.toHaveBeenCalled(); // (asked first)
    fireEvent.click(box()!.querySelector<HTMLButtonElement>("button:not(.primary)")!); // Cancel
    expect(box()!.querySelectorAll("button[data-to]")).toHaveLength(2);
    fireEvent.click(box()!.querySelector('button[data-to="self:"]')!);
    const put = box()!.querySelector<HTMLButtonElement>("button.primary")!;
    expect(put.textContent).toBe("Put it on its own");
    fireEvent.click(put);
    expect(regroup).toHaveBeenCalledWith("self:");
    expect(put.textContent).toBe("Changing…");
    await act(async () => done());
    expect(box()).toBeNull();
  });

  it("(step 35) a refusal is said in the box, which stays, its button there to press again; Esc shuts it", async () => {
    const regroup = vi.fn(() => Promise.reject(new Error("in no group: c1")));
    const node = drawnGroup({ regroup });
    fireEvent.click(groupRow(node)!.querySelector("button.change")!);
    const box = () => node.querySelector<HTMLElement>(".group-box");
    fireEvent.click(box()!.querySelector('button[data-to="lab"]')!);
    await act(async () => {
      fireEvent.click(box()!.querySelector("button.primary")!);
    });
    expect(box()!.querySelector("[role=alert]")!.textContent).toBe("Not changed: in no group: c1");
    expect(box()!.querySelector<HTMLButtonElement>("button.primary")!.disabled).toBe(false);
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    act(() => void box()!.querySelector("button")!.dispatchEvent(esc));
    expect(esc.defaultPrevented).toBe(true); // (the box shut, not Details)
    expect(box()).toBeNull();
  });

  it("(step 35) reads the pane's agents as they come (ui.all_actors): statuses as the list says them, groups of one by name", () => {
    const home = homeOf({
      gatherers: [
        gathererOf("demo", {
          agents: [
            actorOf("c1"),
            actorOf("c2", { status: ["closed", "Closed"] as never }),
            actorOf("c4", { status: ["idle", "Idle"] as never }),
          ],
        }),
        gathererOf("lab", { agents: [actorOf("l1")] }),
        gathererOf("self:s1", { agents: [actorOf("s1")] }), // (no `alone`: its name says it)
      ],
    });
    const node = drawnGroup({ regroup: vi.fn() }, { home });
    expect(groupRow(node)!.querySelector(".via")!.textContent).toBe("with 1 agent"); // (c4: not c2, closed)
    fireEvent.click(groupRow(node)!.querySelector("button.change")!);
    expect(
      [...node.querySelectorAll<HTMLButtonElement>(".group-box button[data-to]")].map((b) => b.dataset.to),
    ).toEqual(["lab", "self:"]);
    fireEvent.click(groupRow(node)!.querySelector("button.change")!);
  });

  it("(step 35) an agent on its own says so, and is offered every group; none for a coordinator, nor in a snapshot", () => {
    const alone = drawnGroup({ regroup: vi.fn() }, { key: key("self:s1", "s1"), info: actorOf("s1") });
    const row = groupRow(alone)!;
    expect(row.querySelector(".nm")!.textContent).toBe("On its own");
    expect(row.querySelector(".via")).toBeNull();
    fireEvent.click(row.querySelector("button.change")!);
    expect(
      [...alone.querySelectorAll<HTMLButtonElement>(".group-box button[data-to]")].map((b) => b.dataset.to),
    ).toEqual(["demo", "lab"]);
    fireEvent.click(row.querySelector("button.change")!);
    alone.remove();
    const crew = drawnGroup({ regroup: vi.fn() }, { info: actorOf("c1", { role: "coordinator" }) });
    expect(groupRow(crew)).toBeNull();
    crew.remove();
    expect(groupRow(drawnGroup({ regroup: vi.fn() }, { snapshot: true }))).toBeNull();
    // no regroup given (a page that offers none): the row, no Change…
    expect(groupRow(drawnGroup())!.querySelector("button.change")).toBeNull();
  });

  it("lists the other apps given to it: one with a panel shown by a click, one with none only listed", () => {
    const openApp = vi.fn();
    const apps = [
      { id: "n1", app: "notes", title: "Notes", label: "Notes", mark: "https://h/apps/mark/notes.svg", panel: true },
      { id: "b1", app: "browser", title: "Browser · github.com", label: "Browser", mark: null, panel: true },
      { id: "g1", app: "galaxia", title: "Lighthouse", label: "Lighthouse", mark: null, panel: false },
    ];
    const node = drawnOwn(own({ apps }), { openApp });
    const given = section(node).querySelector(".own-apps")!;
    expect(given.querySelector(".lbl")!.textContent).toBe("Apps given to it");
    const items = [...given.querySelectorAll<HTMLElement>(".own-app")];
    const names = items.map((i) => i.querySelector(".nm")!.textContent);
    expect(names).toEqual(["Notes", "Browser · github.com", "Lighthouse"]);
    expect(items.map((i) => i.tagName)).toEqual(["BUTTON", "BUTTON", "DIV"]);
    expect(items[0].querySelector("img")!.getAttribute("src")).toBe("https://h/apps/mark/notes.svg");
    expect(items[2].querySelector(".what")!.textContent).toBe("no panel");
    fireEvent.click(items[1]);
    expect(openApp).toHaveBeenCalledWith("browser", "b1");
  });
});

describe("its parts as nodes", () => {
  it("draws an item's row, whole once opened, in a node of its own", async () => {
    const row = contextItemNode(
      itemOf({ group: "Recent history", name: "agent_message", tokens: 3, text: "", clipped: 0 }),
    );
    expect(row.matches("details.item")).toBe(true);
    expect(row.querySelector(".preview.none")!.textContent).toBe("no text");
    row.open = true;
    fireEvent(row, new Event("toggle"));
    await waitFor(() => expect(row.querySelector("pre")!.textContent).toBe("(no text)"));
  });

  it("draws the chips, a click on one changing the types shown", () => {
    const chips = typeChipsNode(null);
    expect(chips.matches(".filters[role=group]")).toBe(true);
    expect(chips.getAttribute("aria-label")).toBe("Message types shown");
    const user = [...chips.querySelectorAll("button")].find((b) => b.textContent === "User")!;
    document.body.append(chips);
    fireEvent.click(user);
    expect(useShown.getState().types.has("user_message")).toBe(false);
  });
});
