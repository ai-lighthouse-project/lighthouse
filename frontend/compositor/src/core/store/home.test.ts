// The home as the page follows it (home.ts): each home -- the whole first, then each made from the one before by its
// changes (applyHomePatch, as followHome makes them) -- handed to the page as a copy of its own, the same objects as
// before where no change reached.
import fs from "node:fs";
import path from "node:path";
import { applyHomePatch } from "@lighthouse/protocol";
import { describe, expect, it } from "vitest";
import type { Home, HomeChange } from "../model/types";
import { HomeCopies } from "./home";

interface Cases {
  homes: Home[];
  cases: { name: string; old: number; new: number; changes: HomeChange[] }[];
}
const fixtures = (): Cases =>
  JSON.parse(
    fs.readFileSync(
      path.join(import.meta.dirname, "../../../../packages/protocol/src/fixtures/home-patches.json"),
      "utf8",
    ),
  ) as Cases;

const AGENT = (channel: string, more: Record<string, unknown> = {}) => ({ channel, status: "idle", last: 1, ...more });
const home = () =>
  ({
    now: 1,
    gatherers: [
      { name: "a", agents: [AGENT("a1"), AGENT("a2")], last: 1 },
      { name: "b", agents: [AGENT("b1")], last: 1 },
    ],
    seen: null,
  }) as unknown as Home;

describe("HomeCopies", () => {
  it("hands each home a copy of the page's own: what the page changes in it, never the home changed next", () => {
    const copies = new HomeCopies();
    const sent = home();
    const got = copies.copy(sent);
    expect(got).toEqual(home());
    expect(got.gatherers[0]).not.toBe(sent.gatherers[0]); // a copy
    got.gatherers[0].agents[0].status = "changed here"; // as the page's modules change what they take
    const next = copies.copy(applyHomePatch(sent, [{ kind: "agent", id: ["a", "a1"], set: { last: 2 } }]));
    expect(next.gatherers[0].agents[0]).toMatchObject({ status: "idle", last: 2 });
  });

  it("keeps the agents and groups no change reached the same objects, and those it reached new", () => {
    const copies = new HomeCopies();
    const h1 = home();
    const first = copies.copy(h1);
    const h2 = applyHomePatch(h1, [
      { kind: "home", id: [], set: { now: 2 } },
      { kind: "agent", id: ["a", "a2"], set: { status: "running" } },
    ]);
    const second = copies.copy(h2);
    expect(second).not.toBe(first);
    expect(second.gatherers[1]).toBe(first.gatherers[1]); // group b: untouched
    expect(second.gatherers[0]).not.toBe(first.gatherers[0]); // group a: one of its agents changed
    expect(second.gatherers[0].agents[0]).toBe(first.gatherers[0].agents[0]); // a1 the same
    expect(second.gatherers[0].agents[1].status).toBe("running");
    const third = copies.copy(
      applyHomePatch(h2, [
        { kind: "group", id: ["a"], set: { agents: ["a3", "a1", "a2"] } },
        { kind: "agent", id: ["a", "a3"], put: AGENT("a3") },
      ]),
    );
    expect(third.gatherers[0].agents.map((a) => a.channel)).toEqual(["a3", "a1", "a2"]);
    expect(third.gatherers[0].agents[1]).toBe(first.gatherers[0].agents[0]);
    expect(third.gatherers[0].agents[2]).toBe(second.gatherers[0].agents[1]);
    expect(third.gatherers[1]).toBe(first.gatherers[1]);
  });

  it("makes the server's homes one change after another, as the watch sends them", () => {
    const { homes, cases } = fixtures();
    const steps = cases.filter((c) => c.new === c.old + 1 && c.name.startsWith("made at random, step"));
    expect(steps.length).toBeGreaterThan(5);
    const copies = new HomeCopies();
    let followed = homes[steps[0].old];
    let got = copies.copy(followed);
    for (const c of steps) {
      const before = got;
      followed = applyHomePatch(followed, c.changes);
      got = copies.copy(followed);
      expect(got, c.name).toEqual(homes[c.new]);
      for (const g of got.gatherers || [])
        for (const a of g.agents || []) {
          const was = before.gatherers.find((x) => x.name === g.name)?.agents.filter((x) => x.channel === a.channel);
          const reached = c.changes.some(
            (x) =>
              (x.kind === "home" && "put" in x) || (x.id[0] === g.name && (x.id.length === 1 || x.id[1] === a.channel)),
          );
          if (was && was.length === 1 && !reached && !(g.agents.filter((x) => x.channel === a.channel).length > 1))
            expect(a, c.name).toBe(was[0]);
        }
    }
  });
});
