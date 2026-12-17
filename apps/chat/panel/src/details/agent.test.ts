// What Details draws from, followed through the page's `lighthouse` (agent.ts): each actor's detail on agents.view, its
// detail alone, handed on as it comes; let go of once no pane shows it; followed again after the connection goes.
import { failure } from "@lighthouse/protocol";
import { afterEach, describe, expect, it, vi } from "vitest";
import { agentOf as anAgent, fakeLighthouse } from "../core/api/testing";
import { key } from "../core/model/keys";
import { agentOf, followAgents, followedNow, stopFollowing } from "./agent";

const ONE = key("demo", "c1"),
  TWO = key("demo", "c2");

afterEach(() => {
  stopFollowing();
  vi.useRealTimers();
});

describe("the agent's detail, followed", () => {
  it("follows each agent shown, its detail alone, and hands each on as it comes", async () => {
    const fake = fakeLighthouse();
    const took: [string, unknown][] = [];
    followAgents([ONE, TWO], (actor, agent) => took.push([actor, agent]));
    expect(fake.made("agents.view")).toEqual([
      { channel: "c1", group: "demo", detail: true },
      { channel: "c2", group: "demo", detail: true },
    ]);
    const first = anAgent({ channel: "c1" });
    fake.streams("agents.view")[0].push({ detail: first });
    await expect(agentOf(ONE)).resolves.toEqual(first);
    const now = anAgent({ channel: "c1", rebuilds: 2 });
    fake.streams("agents.view")[0].push({ detail: now });
    expect(took).toEqual([
      [ONE, first],
      [ONE, now],
    ]);
    await expect(agentOf(ONE)).resolves.toEqual(now); // the newest
  });

  it("lets go of those no pane shows now, and follows one asked for at once", async () => {
    const fake = fakeLighthouse();
    followAgents([ONE, TWO], () => {});
    followAgents([TWO], () => {});
    expect(fake.streams("agents.view")[0].closed).toBe(true);
    expect(followedNow()).toEqual([TWO]);
    const waiting = agentOf(ONE); // a pane's new actor, before the page follows it
    expect(fake.stream("agents.view").args).toEqual({ channel: "c1", group: "demo", detail: true });
    const got = anAgent({ channel: "c1" });
    fake.push("agents.view", { detail: got });
    await expect(waiting).resolves.toEqual(got);
  });

  it("is followed again a second after the connection goes, and says why it is refused", async () => {
    vi.useFakeTimers();
    const fake = fakeLighthouse();
    const took: unknown[] = [];
    followAgents([ONE], (_, agent) => took.push(agent));
    const waiting = agentOf(ONE);
    fake.drop(); // the platform restarting: every stream ends "gone"
    await vi.advanceTimersByTimeAsync(0);
    await expect(waiting).resolves.toBeNull(); // not kept waiting
    expect(fake.streams("agents.view")).toHaveLength(1);
    fake.reopen(); // the platform back
    await vi.advanceTimersByTimeAsync(1000);
    expect(fake.streams("agents.view")).toHaveLength(2);
    fake.stream("agents.view").end(failure("not_found", "demo: no such group"));
    await vi.advanceTimersByTimeAsync(0);
    expect(took).toEqual([{ error: "demo: no such group" }]); // as /api/agent's {error} said
  });
});
