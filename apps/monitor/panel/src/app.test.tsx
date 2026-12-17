// The Monitor's panel on a fake Lighthouse (@lighthouse/kit/testing): the home it follows (home.watch, its fields alone; its
// changes made into it; one that doesn't fit, the stream opened again), each card's turn read once the card is in sight
// (its backend's `cards`), the actor shown and those open marked (layout.watch), a card pressed (the overlay closed, the actor
// shown with the keys held; refused, said), the look's actor at work.
import { failure } from "@lighthouse/protocol";
import { FakeLighthouse } from "@lighthouse/kit/testing";
import { fireEvent } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MonitorApp } from "./app";
import { TOPICS } from "./home";
import { actor, gatherer, homeOf } from "./testing";

/** The cards in sight, as the browser would say: each card observed, told it intersects at once. */
const observed: Element[] = [];
class SeeAll {
  constructor(private readonly fn: (e: { target: Element; isIntersecting: boolean }[]) => void) {}
  observe(n: Element) {
    observed.push(n);
    queueMicrotask(() => this.fn([{ target: n, isIntersecting: true }]));
  }
  unobserve() {}
  disconnect() {}
}

let box: HTMLElement;
let fake: FakeLighthouse;
let app: MonitorApp;
const MANIFEST = {
  name: "monitor",
  label: "Monitor",
  capabilities: { home: true, chat: true, layout: true, notifications: true },
};
const home = () =>
  homeOf([
    gatherer("g", [
      actor("g", "a1", { status: "running", name: { text: "Parser", by: "user" }, avatar: "animal/fox", cwd: "/w" }),
      actor("g", "a2", { last_user_message: "fix it" }),
    ]),
  ]);
const cards = () => [...box.querySelectorAll<HTMLElement>(".m-card")];
/** What its backend was asked for its cards (`cards`), each request's body. */
const cardsAsked = () =>
  fake
    .made("request")
    .filter((r) => r.path === "cards")
    .map((r) => r.body);

beforeEach(() => {
  vi.stubGlobal("IntersectionObserver", SeeAll);
  observed.length = 0;
  box = document.createElement("div");
  document.body.append(box);
  fake = new FakeLighthouse({ manifest: MANIFEST, firstParty: true });
  fake.answers.request = ({ path, body }: { path: string; body: { actors: string[][] } }) => {
    if (path !== "cards") throw new Error(`${path}: not the Monitor's`);
    return {
      actors: body.actors.map(([g, c]) => ({ gatherer: g, channel: c, turns: 2, said: `${c} done`, calls: 3 })),
    };
  };
  app = new MonitorApp(fake.lighthouse, box);
  app.start();
});
afterEach(() => {
  app.stop();
  box.remove();
  vi.unstubAllGlobals();
});

describe("the Monitor's panel", () => {
  it("follows the home's fields it reads alone, drawing it as it comes and as it changes", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    expect(fake.stream("home.watch").args).toEqual({ topics: TOPICS });
    expect(cards()).toHaveLength(0); // (nothing till the home has come)
    fake.push("home.watch", { home: home(), v: 1 });
    expect(box.querySelector("h2")?.textContent).toBe("2 agents");
    expect(cards().map((c) => c.dataset.key)).toEqual(["g\u0000a1", "g\u0000a2"]);
    // a change: the second actor asks the reader something -- its card in the column first
    fake.push("home.watch", {
      v: 2,
      base: 1,
      changes: [{ kind: "agent", id: ["g", "a2"], set: { status: "asking", asking: { kind: "plan" } } }],
    });
    expect([...box.querySelectorAll(".m-col")].map((c) => c.getAttribute("aria-label"))).toEqual([
      "Waiting for you",
      "Running",
    ]);
    expect(box.querySelector(".m-card.asking .c-now.ask")?.textContent).toContain("A plan to approve");
  });

  it("opens the stream again, the home whole, when a change does not fit the home it has", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    fake.push("home.watch", { home: home(), v: 1 });
    fake.push("home.watch", { v: 3, base: 2, changes: [] }); // (not this home's)
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(2));
    expect(fake.streams("home.watch")[0].closed).toBe(true);
    fake.push("home.watch", { home: homeOf([gatherer("g", [actor("g", "a3")])]), v: 7 });
    expect(cards().map((c) => c.dataset.key)).toEqual(["g\u0000a3"]);
  });

  it("reads each card's turn once it is in sight, and again only when its agent changed", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    fake.push("home.watch", { home: home(), v: 1 });
    expect(box.querySelector(".m-card .c-wait")?.textContent).toBe("…"); // nothing read yet
    await vi.waitFor(() => expect(cardsAsked()).toHaveLength(1));
    expect(cardsAsked()[0]).toEqual({
      actors: [
        ["g", "a1", "/w"],
        ["g", "a2", null],
      ],
    });
    await vi.waitFor(() => expect(box.querySelector(".m-card .c-wait")).toBeNull());
    expect(cards()[1].querySelector(".c-now.said")?.textContent).toBe("Said:a2 done");
    expect(cards()[1].querySelector(".c-foot")?.textContent).toBe("3 callsturn 2");
    // an actor changed (its latest activity): it alone read again
    fake.push("home.watch", { v: 2, base: 1, changes: [{ kind: "agent", id: ["g", "a2"], set: { last: 200 } }] });
    await vi.waitFor(() => expect(cardsAsked()).toHaveLength(2), { timeout: 3000 });
    expect(cardsAsked()[1]).toEqual({ actors: [["g", "a2", null]] });
  });

  it("marks the agent shown and those open in a pane, as the page tells it", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    fake.push("home.watch", { home: home(), v: 1 });
    fake.push("layout.watch", {
      tabs: [],
      shown: [
        { group: "g", item: "a2", focus: true },
        { group: "g", item: "a1", focus: false },
      ],
      front: true,
    });
    expect(cards().map((c) => [c.getAttribute("aria-current"), c.dataset.open ?? null])).toEqual([
      ["false", "true"],
      ["true", null],
    ]);
  });

  it("closes itself and shows a card's agent as a click on its row shows it, saying why when it can't", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    fake.push("home.watch", { home: home(), v: 1 });
    fireEvent.click(cards()[1], { metaKey: true });
    await vi.waitFor(() => expect(fake.made("layout.show")).toHaveLength(1));
    expect(fake.made("ui.close")).toHaveLength(1);
    expect(fake.made("layout.show")[0]).toEqual({
      group: "g",
      item: "a2",
      keys: { alt: false, shift: false, ctrl: false, meta: true },
    });
    fake.answers["layout.show"] = () => {
      throw failure("not_found", "a1: no such agent of g");
    };
    fireEvent.click(cards()[0]);
    await vi.waitFor(() => expect(fake.made("notify.say")).toEqual([{ text: "Not shown: a1: no such agent of g" }]));
  });

  it("draws an agent at work as the look says: acting, or simple", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    fake.push("home.watch", { home: home(), v: 1 });
    expect(cards()[0].querySelector(".c-pic.acting .buddy")).not.toBeNull(); // (simple, until the look says)
    fake.push("ui.theme", { mode: "light", vars: {}, avatar: "acting" });
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(cards()[0].querySelector(".c-pic.acting svg.stage")).not.toBeNull();
    fake.push("ui.theme", { mode: "light", vars: {}, avatar: "simple" });
    expect(cards()[0].querySelector(".c-pic.acting .buddy")).not.toBeNull();
  });

  it("keeps each column's fold, pressed, in this browser", async () => {
    await vi.waitFor(() => expect(fake.streams("home.watch")).toHaveLength(1));
    fake.push("home.watch", { home: home(), v: 1 });
    const running = () => box.querySelector<HTMLElement>('.m-col[aria-label="Running"]')!;
    fireEvent.click(running().querySelector(".m-head")!);
    expect(running().classList.contains("folded")).toBe(true);
    expect(JSON.parse(localStorage.getItem("ag-platform-monitor-folded")!)).toEqual(["Saved", "Closed", "Running"]);
    fireEvent.click(running().querySelector(".m-head")!);
    expect(running().classList.contains("folded")).toBe(false);
  });
});
