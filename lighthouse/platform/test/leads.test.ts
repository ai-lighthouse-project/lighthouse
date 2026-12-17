// Subagents' places and lifetimes (step 26: relationships/leads.ts), in relationships/ whole (relationships_home.ts's
// fixture) over a fake agent service that keeps roles and statuses: where a subagent goes for each kind of asker, an
// actor made the lead of a folder of its own (its role, its node, its scope, the record a restart keeps), its subagent
// filed there and given its executor where its starter's is; and the folder going with its last subagent unless
// something in it was touched, the lead closed closing the subagents the reader did not touch.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { fileIn, mk, pathTo, view } from "./list_view.ts";
import { Refused } from "../src/relationships/errors.ts";
import type { Instance } from "../src/interfaces/relationships.ts";
import { manifest, notFound, type Row, withAgents as home } from "./relationships_home.ts";

const folders = (p: ReturnType<typeof home>) => view(p);
const pathOf = (p: ReturnType<typeof home>, fid: number | null) => pathTo(p, fid);

describe("where a subagent goes (step 26)", () => {
  it("makes an ordinary agent the lead of a folder of its own, where it is filed, named for it", async () => {
    const rows: Row[] = [
      { session_id: "p1", gatherer: "g", cwd: "", name: "Fix the editor" },
      { session_id: "s1", gatherer: "g", cwd: "" },
      { session_id: "s2", gatherer: "g", cwd: "" },
    ];
    const p = home(rows);
    const work = mk(p, "Work");
    fileIn(p, ["p1"], work);
    const got = await p.places.application.place("p1", null, null, true);
    const fid = (got.then as Row).folder as number;
    assert.deepEqual(got, {
      group: "g",
      then: { folder: fid, subagent: true },
      lead: { folder: "Work/Fix the editor" },
    });
    assert.equal(pathOf(p, fid), "Work/Fix the editor", "in the folder the asker is filed in");
    assert.deepEqual(p.asked("set_role"), [{ agent: "p1", role: "coordinator" }]);
    assert.equal(p.places.over.overs().p1, `folder:${fid}`, "its node kept");
    const scoped = p.asked("set_scope").find((a) => a.coordinator === "p1");
    assert.ok(scoped, "its scope set");
    assert.deepEqual(p.places.leads.leads(), new Set(["p1"]));
    assert.equal(folders(p).filed.p1, work, "it stays where it was filed");
    assert.equal(await p.places.links.coordinator("p1"), false, "and keeps its task, as the agent it was");
    // started, its subagent filed there before its first message -- and kept as its subagent
    const shown = await p.places.application.placed("p1", "s1", "g", got.then);
    assert.deepEqual(shown, { saved: false, folder: null }, "(its own folder, as the lead names it)");
    assert.equal(folders(p).filed.s1, fid);
    // a second: the same folder, its lead told nothing again
    const again = await p.places.application.place("p1", null, null, true);
    assert.deepEqual(again, { group: "g", then: { folder: fid, subagent: true } });
    await p.places.application.placed("p1", "s2", "g", again.then);
    assert.equal(folders(p).filed.s2, fid);
    assert.equal(p.asked("set_role").length, 1);
    // the home says it is a lead: the page draws it at its folder's top, as any coordinator agent
    const joined = p.places.join({
      gatherers: [{ name: "g", agents: [{ channel: "p1", role: "coordinator" }, { channel: "s1" }] }],
    }) as { gatherers: { agents: Row[] }[] };
    assert.deepEqual(joined.gatherers[0].agents[0], {
      channel: "p1",
      role: "coordinator",
      over: `folder:${fid}`,
      lead: true,
    });
    assert.deepEqual(joined.gatherers[0].agents[1], { channel: "s1" });
    // and of a subagent, whether the reader touched it (by its channel, or the one it was started as): the page shows
    // one not touched never finished
    const subs = () =>
      (
        p.places.join({
          gatherers: [
            {
              name: "g",
              agents: [
                { channel: "s1", subagent: true },
                { channel: "s2", subagent: true, session: { session_id: "s2", started_as: "old" } },
                { channel: "o", started_by: "p1" },
              ],
            },
          ],
        }) as { gatherers: { agents: Row[] }[] }
      ).gatherers[0].agents.map((a) => a.touched ?? false);
    assert.deepEqual(subs(), [false, false, false]);
    p.places.marks.touch("g", ["s1", "old", "o"]);
    assert.deepEqual(subs(), [true, true, false], "(an agent not started as a subagent: never said)");
  });

  it("names an unnamed asker's folder short and clear, beside its namesakes, at its group's top", async () => {
    const p = home([{ session_id: "0123456789abcdef", gatherer: "g", cwd: "" }]);
    mk(p, "Subagents of 01234567");
    const got = await p.places.application.place("0123456789abcdef", null, null, true);
    assert.equal(got.lead && (got.lead as Row).folder, "Subagents of 01234567 2");
  });

  it("puts a coordinator agent's subagents where its agents go: its folder, where it is filed, the group it names", async () => {
    const rows: Row[] = [
      { session_id: "cf", gatherer: "g", cwd: "", role: "coordinator" },
      { session_id: "cg", gatherer: "g", cwd: "", role: "coordinator" },
      { session_id: "ca", gatherer: "self:ca", cwd: "", role: "coordinator" },
    ];
    const p = home(rows);
    const f = mk(p, "Team");
    p.places.over.setOver("cf", `folder:${f}`);
    p.places.over.setOver("ca", "all");
    assert.deepEqual(await p.places.application.place("cf", null, null, true), {
      group: "g",
      then: { folder: f, subagent: true },
    });
    assert.deepEqual(await p.places.application.place("cg", null, null, true), {
      group: "g",
      then: { folder: null, subagent: true },
    });
    await assert.rejects(p.places.application.place("ca", null, null, true), (err: Error) => {
      assert.ok(err instanceof Refused && /which group\?/.test(err.message), err.message);
      return true;
    });
    assert.deepEqual(await p.places.application.place("ca", null, "h", true), {
      group: "h",
      then: { folder: null, subagent: true },
    });
    // over a group or over everything, filed in a folder: there, beside it
    const lab = mk(p, "Lab");
    fileIn(p, ["cg", "ca"], lab);
    assert.deepEqual(await p.places.application.place("cg", null, null, true), {
      group: "g",
      then: { folder: lab, subagent: true },
    });
    assert.deepEqual(await p.places.application.place("ca", null, "h", true), {
      group: "h",
      then: { folder: lab, subagent: true },
    });
    assert.deepEqual(p.asked("set_role"), [], "no lead made of a coordinator agent");
    assert.equal((await p.places.application.placed("cg", "x", "g", { folder: null, subagent: true })) !== null, true);
  });

  it("leaves a lead the app access of the agent it was, where a coordinator agent the user started coordinates", async () => {
    const rows: Row[] = [
      { session_id: "p1", gatherer: "g", cwd: "" },
      { session_id: "c", gatherer: "g", cwd: "", role: "coordinator" },
    ];
    const p = home(rows);
    const work = path.join(p.home, "work");
    fs.mkdirSync(work);
    const pad = await p.places.instances.open("pad", "g", work); // (a task's app, in no task)
    await p.places.application.place("p1", null, null, true);
    const row = async (id: string) => (await p.places.agents.sessions()).find((r) => r.session_id === id) as Row;
    assert.equal((await row("p1")).lead, true, "its row marked, as every row relationships/ reads");
    assert.equal(p.places.toolParts().marked({ ...rows[0] }).lead, true, "and every row agents/' tools decide by");
    assert.equal(p.places.marked({ session_id: "x", role: "coordinator" }).lead, undefined);
    assert.deepEqual(
      (await p.places.access.usable(await row("p1"))).map(([i, why]) => [i.id, why]),
      [[pad.id, "your group"]],
      "every instance of its group, as any agent (2026-12-10: no task access)",
    );
    assert.equal(await p.places.access.mayUse(pad, { gatherer: "g", channel: "p1" }), true);
    assert.deepEqual(
      (await p.places.access.usable(await row("c"))).map(([i, why]) => [i.id, why]),
      [[pad.id, "you coordinate this group"]],
    );
    assert.equal(await p.places.access.mayUse(pad, { gatherer: "g", channel: "c" }), true);
    await p.places.links.link("g", pad.id, "p1"); // (as its app makes it its own: step 44)
    assert.equal(
      await p.places.access.mayUse(pad, { gatherer: "g", channel: "p1" }),
      true,
      "its app's own agent: as any agent",
    );
  });

  it("never takes a lead for its group's coordinator agent while it is made one or made ordinary again", async () => {
    // Its record kept before its role is set (`make`), and its role set back before its record goes (`release`): a
    // row read in between -- a call of its tools then -- is the actor it was, never its group's coordinator agent
    // (relationships/' `marked`: a "coordinator" row with no record of a lead).
    const rows: Row[] = [
      { session_id: "p1", gatherer: "g", cwd: "" },
      { session_id: "s1", gatherer: "g", cwd: "" },
    ];
    const p = home(rows);
    const work = path.join(p.home, "work");
    fs.mkdirSync(work);
    await p.places.instances.open("pad", "g", work); // (a task's app, in no task: a group's coordinator coordinates it)
    const seen: [string, string[]][] = [];
    const agents = p.agents as unknown as { call: (op: string, a: Row) => Promise<unknown> };
    const call = agents.call;
    agents.call = async (op, a) => {
      const got = await call(op, a);
      if (op === "set_role" && a.agent === "p1") {
        const row = (await p.places.agents.sessions()).find((r) => r.session_id === "p1") as Row;
        seen.push([String(a.role), (await p.places.access.usable(row)).map(([, why]) => why)]);
      }
      return got;
    };
    const got = await p.places.application.place("p1", null, null, true);
    await p.places.application.placed("p1", "s1", "g", got.then);
    p.status.s1 = "closed";
    await p.places.leads.settle();
    assert.deepEqual(p.places.leads.leads(), new Set(), "ordinary again");
    assert.deepEqual(seen, [
      ["coordinator", ["your group"]],
      ["null", ["your group"]],
    ]);
  });

  it("refuses a subagent to an agent on its own, saying why", async () => {
    const p = home([{ session_id: "solo", gatherer: "self:solo", cwd: "" }]);
    await assert.rejects(p.places.application.place("solo", null, null, true), /an agent on its own/);
    assert.deepEqual(p.asked("set_role"), []);
  });

  it("keeps nothing of a lead its role was refused for", async () => {
    const p = home([{ session_id: "p1", gatherer: "g", cwd: "" }]);
    const rows = p.agents as unknown as { call: (op: string, a: Row) => Promise<unknown> };
    const call = rows.call;
    rows.call = async (op, a) =>
      op === "set_role" ? Promise.reject(notFound("no agent p1 started here")) : call(op, a);
    await assert.rejects(p.places.application.place("p1", null, null, true));
    assert.deepEqual(folders(p).folders, [], "its folder made, then gone again");
    assert.equal(p.places.over.overs().p1, undefined);
    assert.deepEqual(p.places.leads.leads(), new Set());
  });

  it("keeps the leads' records across a restart", async () => {
    const rows: Row[] = [{ session_id: "p1", gatherer: "g", cwd: "" }];
    const p = home(rows);
    const got = await p.places.application.place("p1", null, null, true);
    await p.places.application.placed("p1", "s1", "g", got.then);
    const again = home(rows, { home: p.home });
    assert.deepEqual(again.places.leads.leads(), new Set(["p1"]));
    assert.equal(again.places.leads.folderOf("p1"), (got.then as Row).folder);
  });

  it("opens a subagent's executor on its starter's executor's machine, at its starter's folder", async () => {
    const rows: Row[] = [
      { session_id: "p1", gatherer: "g", cwd: "" },
      { session_id: "s1", gatherer: "g", cwd: "" },
      { session_id: "q1", gatherer: "g", cwd: "" },
      { session_id: "s2", gatherer: "g", cwd: "" },
    ];
    const executor = manifest("executor", { instances: "per-folder", executor: true } as Partial<Manifest>);
    const p = home(rows, { apps: [executor] });
    const work = path.join(p.home, "work");
    const other = path.join(p.home, "other");
    fs.mkdirSync(work);
    fs.mkdirSync(other);
    rows[0].cwd = work;
    rows[1].cwd = other; // (its own folder elsewhere: its executor at its starter's all the same)
    rows[3].cwd = other;
    const theirs = (await p.places.serving.openOwn(rows[0])) as Instance;
    const got = await p.places.application.place("p1", null, null, true);
    await p.places.application.placed("p1", "s1", "g", got.then);
    const mine = p.places.instances.heldOf("g").find(([i]) => i.agent === "s1")?.[0];
    assert.ok(mine, "its own executor");
    assert.deepEqual([mine.folder, mine.machine ?? "local"], [theirs.folder, theirs.machine ?? "local"]);
    // a starter that runs its own tools (no executor): its subagent runs its own too
    const q = await p.places.application.place("q1", null, null, true);
    await p.places.application.placed("q1", "s2", "g", q.then);
    assert.equal(
      p.places.instances.heldOf("g").find(([i]) => i.agent === "s2"),
      undefined,
    );
    // its filing refused (its folder deleted meanwhile): refused, and its executor opened all the same
    rows.push({ session_id: "s3", gatherer: "g", cwd: other });
    const late = await p.places.application.place("p1", null, null, true);
    p.places.filing.folders.delete(`folder:${(late.then as Row).folder as number}`);
    await assert.rejects(p.places.application.placed("p1", "s3", "g", late.then), Refused);
    assert.ok(p.places.instances.heldOf("g").some(([i]) => i.agent === "s3"));
  });
});

describe("how long a lead's folder lasts (step 26)", () => {
  /** A lead p1 (filed in Work) with subagents s1, s2 in its folder. */
  async function led(status: Record<string, string> = {}) {
    const rows: Row[] = [
      { session_id: "p1", gatherer: "g", cwd: "", name: "Lead" },
      { session_id: "s1", gatherer: "g", cwd: "" },
      { session_id: "s2", gatherer: "g", cwd: "" },
      { session_id: "parent", gatherer: "g", cwd: "", role: "coordinator" },
    ];
    const p = home(rows, { status });
    const work = mk(p, "Work");
    fileIn(p, ["p1"], work);
    for (const s of ["s1", "s2"]) {
      const got = await p.places.application.place("p1", null, null, true);
      await p.places.application.placed("p1", s, "g", got.then);
    }
    const fid = p.places.leads.folderOf("p1") as number;
    return { ...p, fid, work };
  }

  it("lets the folder go with its last subagent closed, the lead ordinary again", async () => {
    const p = await led();
    assert.deepEqual(await p.places.leads.settle(), [], "its subagents open: kept");
    p.status.s1 = "closed";
    assert.deepEqual(await p.places.leads.settle(), [], "one open still: kept");
    p.status.s2 = "closed";
    assert.deepEqual(await p.places.leads.settle(), [p.fid]);
    assert.ok(!folders(p).folders.some((f) => f.id === p.fid), "the folder gone");
    assert.deepEqual([folders(p).filed.s1, folders(p).filed.s2], [p.work, p.work], "what was in it moved up");
    assert.deepEqual(p.asked("set_role").at(-1), { agent: "p1", role: null });
    assert.equal(p.places.over.overs().p1, undefined);
    assert.deepEqual(p.places.leads.leads(), new Set());
    assert.deepEqual(p.asked("stop"), [], "the lead is not closed: it goes on with its own task");
    assert.deepEqual(await p.places.leads.settle(), [], "a repeat changes nothing");
  });

  it("keeps a folder the reader touched, or one with an agent they touched, and its lead", async () => {
    const p = await led({ s1: "closed", s2: "closed" });
    await p.places.treeCalls.rename({ node: `folder:${p.fid}`, name: "Kept" });
    assert.deepEqual(await p.places.leads.settle(), []);
    assert.ok(folders(p).folders.some((f) => f.id === p.fid));
    assert.deepEqual(p.places.leads.leads(), new Set(["p1"]), "its coordinator agent while it is there");
    const q = await led({ s1: "closed", s2: "closed" });
    q.reader.touch("g", ["s2"]); // (messaged from Chat, say)
    assert.deepEqual(await q.places.leads.settle(), []);
  });

  it("closes the subagents the reader did not touch once their lead is closed", async () => {
    const p = await led();
    p.reader.touch("g", ["s2"]);
    p.status.p1 = "closed";
    assert.deepEqual(await p.places.leads.settle(), [], "s2, touched and open: the folder stays");
    assert.deepEqual(
      p.asked("stop"),
      [{ agent: "s1" }],
      "s1 closed as the list's x closes one (its commands: the call back's)",
    );
    assert.equal(p.status.s2, undefined, "s2 left open");
    p.status.s2 = "closed";
    assert.deepEqual(await p.places.leads.settle(), [], "s2 touched: kept all the same");
    const q = await led();
    q.status.p1 = "closed";
    assert.deepEqual(await q.places.leads.settle(), [q.fid], "none touched: all closed, the folder gone");
    assert.deepEqual(
      q.asked("stop").map((a) => a.agent),
      ["s1", "s2"],
    );
  });

  it("closes the lead and its subagents when closing their folder", async () => {
    const p = await led();
    p.places.over.setOver("parent", `folder:${p.work}`);
    await p.places.treeCalls.shut({ node: `folder:${p.fid}` }, "close");
    assert.deepEqual(
      p
        .asked("stop")
        .map((a) => a.agent)
        .sort(),
      ["p1", "s1", "s2"],
    );
    assert.equal(p.places.leads.folderOf("p1"), p.fid, "closing keeps the coordinator role and scope");
  });

  it("closes the lead once when closing a folder containing its filing and scope", async () => {
    const p = await led();
    await p.places.treeCalls.shut({ node: `folder:${p.work}` }, "close");
    assert.deepEqual(
      p
        .asked("stop")
        .map((a) => a.agent)
        .sort(),
      ["p1", "s1", "s2"],
    );
  });

  it("makes a lead ordinary again once the reader deleted its folder, never closing it", async () => {
    const p = await led();
    await p.places.treeCalls.remove({ node: `folder:${p.fid}` });
    assert.deepEqual(p.asked("stop"), [], "not closed for its folder gone (as a coordinator agent over nothing is)");
    assert.deepEqual(await p.places.leads.settle(), [p.fid]);
    assert.deepEqual(p.asked("set_role").at(-1), { agent: "p1", role: null });
    assert.deepEqual(p.places.leads.leads(), new Set());
  });

  it("looks again as the agent layer rings a change -- the call log's aside -- handing each on as it came", async () => {
    const p = await led({ s1: "closed", s2: "closed" });
    Object.assign(p.places.leads.timing, { settle: 0.01, most: 0.05 });
    async function* rings() {
      yield { v: 1, group: "g", agent: "s1", what: "llm" };
      yield { v: 2, group: "g", agent: "s2", what: "" };
    }
    const seen: unknown[] = [];
    for await (const r of p.places.leads.follow(rings())) seen.push(r.v);
    assert.deepEqual(seen, [1, 2]);
    for (let i = 0; i < 100 && p.places.leads.leads().size; i++) await new Promise((ok) => setTimeout(ok, 10));
    assert.deepEqual(p.places.leads.leads(), new Set(), "looked at: its folder gone");
    p.places.leads.stop();
  });

  it("leaves a folder a placement holds: a new lead's is empty until its subagent is filed", async () => {
    const rows: Row[] = [{ session_id: "p1", gatherer: "g", cwd: "" }];
    const p = home(rows);
    const got = await p.places.application.place("p1", null, null, true);
    assert.deepEqual(await p.places.leads.settle(), [], "held");
    rows.push({ session_id: "s1", gatherer: "g", cwd: "" });
    await p.places.application.placed("p1", "s1", "g", got.then);
    assert.equal(folders(p).filed.s1, (got.then as Row).folder);
    assert.deepEqual(await p.places.leads.settle(), [], "filed, open");
  });
});
