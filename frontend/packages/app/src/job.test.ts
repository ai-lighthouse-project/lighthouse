// (1.19) An app's own agents closed by the app (agents.close), and a job on one (here.agents.job: started, its turn
// waited for, closed) -- the job's rules alone (parts.ts's `job`, its agent's states scripted), then through the fake
// Lighthouse, which closes only the instance's own as the platform does.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import { NotFound, Refused, type JobEnded } from "./index.ts";
import { job, JOB_EVERY, type JobAgents } from "./parts.ts";
import { FakeLighthouse, manifestOf } from "./testing.ts";

/** An agents part whose states come from `states`, one each look (the last kept); what it was asked, in order. */
function scripted(states: (string | Error)[]) {
  const asked: string[] = [];
  let n = 0;
  const agents: JobAgents = {
    start: async (text, options) => (asked.push(`start ${text} ${JSON.stringify(options)}`), "j1"),
    state: async (channel) => {
      const s = states[Math.min(n++, states.length - 1)];
      asked.push(`state ${channel}`);
      if (s instanceof Error) throw s;
      return { status: s };
    },
    close: async (channel) => void asked.push(`close ${channel}`),
  };
  return { agents, asked };
}
const instant = async () => undefined;

describe("(1.19) a job's rules", () => {
  it("waits while it starts, works, runs background tasks, asks, retries; done once idle -- then closed", async () => {
    const { agents, asked } = scripted(["starting", "running", "background", "asking", "error", "running", "idle"]);
    const got = await job(agents, "sort the mail", { model: "haiku", kind: "triage" }, instant);
    assert.deepEqual(got, { agent: "j1", channel: "j1", ended: "done", status: "idle" });
    assert.equal(asked[0], 'start sort the mail {"model":"haiku","kind":"triage"}'); // (no timeout passed on)
    assert.equal(asked.filter((a) => a.startsWith("state")).length, 7);
    assert.equal(asked.at(-1), "close j1");
  });

  it("a turn cut off is done; one that could not start is failed -- each closed", async () => {
    for (const [last, ended] of [
      ["stopped", "done"],
      ["failed", "failed"],
    ]) {
      const { agents, asked } = scripted(["running", last]);
      assert.equal((await job(agents, "x", {}, instant)).ended, ended);
      assert.equal(asked.at(-1), "close j1");
    }
  });

  it("closed meanwhile (by the user, or with its instance): gone, not closed again", async () => {
    const { agents, asked } = scripted(["running", "closed"]);
    assert.equal((await job(agents, "x", {}, instant)).ended, "gone");
    assert.ok(!asked.some((a) => a.startsWith("close")));
  });

  it("not known to agents.state yet (its harness has said nothing): it waits", async () => {
    const nobody = new NotFound("no agent j1");
    const { agents, asked } = scripted([nobody, nobody, "running", "idle"]);
    assert.equal((await job(agents, "x", {}, instant)).ended, "done");
    assert.equal(asked.filter((a) => a.startsWith("state")).length, 4);
    assert.equal(asked.at(-1), "close j1");
  });

  it("at work past its timeout: closed all the same, said so", async () => {
    const { agents, asked } = scripted(["running"]);
    const t0 = Date.now();
    const got = await job(
      agents,
      "x",
      { timeout: 0.05 },
      (ms) => new Promise((ok) => setTimeout(ok, Math.min(ms, 10))),
    );
    assert.deepEqual(got, { agent: "j1", channel: "j1", ended: "timeout", status: "running" });
    assert.ok(Date.now() - t0 >= 50);
    assert.equal(asked.at(-1), "close j1");
  });

  it("idle before it was ever seen at work is no end yet (its message not there yet): it waits", async () => {
    const { agents, asked } = scripted(["idle", "idle", "running", "idle"]);
    assert.equal((await job(agents, "x", {}, instant)).ended, "done");
    assert.equal(asked.filter((a) => a.startsWith("state")).length, 4);
  });

  it("anything thrown while it waits closes it first, then is thrown", async () => {
    const { agents, asked } = scripted(["running", new Refused("not yours")]);
    await assert.rejects(job(agents, "x", {}, instant), Refused);
    assert.equal(asked.at(-1), "close j1");
  });
});

describe("(1.19) agents.close and agents.job on the fake Lighthouse", () => {
  let fake: FakeLighthouse;
  before(async () => {
    fake = await FakeLighthouse.start(() => undefined, {
      manifest: manifestOf({ name: "sorter", label: "Sorter", capabilities: { message_agents: true } }),
    });
  });
  after(async () => {
    await fake.close();
  });

  it("closes its own agent alone, as the platform does", async () => {
    const inst = await fake.open();
    await fake.attach(inst, "c1"); // (attached, not its own)
    const here = fake.lighthouse.at(inst);
    const mine = await here.agents.start("go");
    assert.equal((await here.agents.state(mine)).status, "starting"); // (at work till its message reached it)
    await here.agents.close(mine);
    assert.deepEqual(fake.agentsClosed, [mine]);
    assert.equal((await here.agents.state(mine)).status, "closed");
    await assert.rejects(here.agents.close("c1"), Refused);
    await assert.rejects(here.agents.close("c9"), Refused);
    assert.deepEqual(fake.agentsClosed, [mine]);
  });

  it("runs a job: started as its own, its turn waited for, then closed", async () => {
    const inst = await fake.open();
    const before = fake.started.length;
    const running: Promise<JobEnded> = fake.lighthouse.at(inst).agents.job("sort these 3 threads", { name: "Sorting" });
    const channel = `agent-${before + 1}`;
    const deadline = Date.now() + 3000;
    while (fake.started.length === before && Date.now() < deadline) await new Promise((ok) => setTimeout(ok, 10));
    assert.deepEqual(fake.started.at(-1), { channel, text: "sort these 3 threads", name: "Sorting" });
    fake.setState(channel, { status: "running", turn_over: false });
    await new Promise((ok) => setTimeout(ok, JOB_EVERY / 2));
    fake.setState(channel, { status: "idle", turn_over: true });
    assert.deepEqual(await running, { agent: channel, channel, ended: "done", status: "idle" });
    assert.ok(fake.agentsClosed.includes(channel));
  });
});
