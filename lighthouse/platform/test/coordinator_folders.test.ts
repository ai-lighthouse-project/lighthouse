import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { mk } from "./list_view.ts";
import { platform, type Row } from "./relationships_home.ts";

describe("coordinator scopes", () => {
  for (const root of [false, true]) {
    it(`shares one session across independent platforms starting at ${root ? "the root" : "a folder or its legacy group"}`, async () => {
      const rows: Row[] = [];
      let entered!: () => void;
      let resume!: () => void;
      const firstStart = new Promise<void>((resolve) => (entered = resolve));
      const finishFirst = new Promise<void>((resolve) => (resume = resolve));
      const requested: unknown[] = [];
      const answer = async (op: string, args: Row) => {
        if (op !== "start") return rows.find((row) => row.session_id === args.agent);
        const spec = args.spec as Row;
        const id = spec.reserved_id;
        requested.push(id);
        assert.equal(Boolean(spec.alone), root);
        if (!rows.find((row) => row.session_id === id)) {
          rows.push({ session_id: id, gatherer: root ? `self:${id}` : spec.group, role: "coordinator" });
          entered();
          await finishFirst;
        }
        return { agent: id };
      };
      const first = platform({
        rows,
        answer: (op, args) => (["start", "session"].includes(op) ? answer(op, args) : undefined),
      });
      const second = platform({
        rows,
        home: first.home,
        answer: (op, args) => {
          // The folder is shared even if only the first instance has this group's settings.
          if (!root && op === "group_names") return ["h"];
          if (["start", "session"].includes(op)) return answer(op, args);
        },
      });
      const node = root ? "all" : `folder:${mk(first, "Work")}`;
      if (!root) first.places.kept.setGroup(node, "g");
      const started = first.places.startCoordinator(node);
      try {
        await Promise.race([firstStart, started]);
        assert.deepEqual(await second.places.coordinators.follow(), {});
        assert.deepEqual(second.places.over.overs(), {});
        const other = await second.places.startCoordinator(root ? "all" : "group:g");
        assert.equal(other.session_id, rows[0]?.session_id);
        assert.equal(other.over, node);
        assert.deepEqual(requested, [other.session_id, other.session_id]);
        assert.equal(rows.length, 1);
      } finally {
        resume();
        await started;
      }
      assert.deepEqual(first.places.over.overs(), { [String(rows[0].session_id)]: node });
      assert.equal(first.places.over.assignments().pending.size, 0);
    });
  }

  it("recovers the same reserved session after a failed start or a lost reply", async () => {
    const rows: Row[] = [];
    const requested: unknown[] = [];
    const groups: unknown[] = [];
    const p = platform({
      rows,
      answer: (op, args) => {
        if (op === "session") return rows.find((row) => row.session_id === args.agent);
        if (op !== "start") return undefined;
        const spec = args.spec as Row;
        const id = spec.reserved_id;
        requested.push(id);
        groups.push(spec.group);
        if (requested.length === 1) throw new Error("start failed before writing");
        if (spec.group === "g" && rows.length === 0) throw new Error("the old group is gone");
        if (requested.length === 2) {
          rows.push({ session_id: id, gatherer: spec.group, role: "coordinator" });
          throw new Error("reply lost after writing");
        }
        return { agent: id };
      },
    });
    const node = `folder:${mk(p, "Work")}`;
    p.places.kept.setGroup(node, "g");
    await assert.rejects(p.places.startCoordinator(node), /before writing/);
    assert.equal(rows.length, 0);
    p.places.kept.setGroup(node, "h");
    await assert.rejects(p.places.startCoordinator(node), /after writing/);
    assert.deepEqual(p.places.over.overs(), {});
    p.places.kept.setGroup(node, "another");
    const retry = await p.places.startCoordinator(node);
    assert.equal(retry.session_id, rows[0].session_id);
    assert.equal(retry.gatherer, "h");
    assert.deepEqual(requested, [retry.session_id, retry.session_id, retry.session_id]);
    assert.deepEqual(groups, ["g", "h", "another"]);
    assert.equal(p.places.over.assignments().pending.size, 0);
  });

  it("waits for a subagent folder's lead to acquire its coordinator role", async () => {
    const lead = { session_id: "lead", gatherer: "g", role: "" };
    const { places, agents } = platform({
      rows: [lead],
      answer: (op) => (op === "session" ? lead : undefined),
    });
    const folder = `folder:${mk({ places }, "Work")}`;
    assert.equal(places.over.setOver(lead.session_id, folder), true);
    await assert.rejects(places.startCoordinator(folder), /coordinator is changing/);
    lead.role = "coordinator";
    assert.equal((await places.startCoordinator(folder)).session_id, lead.session_id);
    assert.equal(
      agents.asked.some(([op]) => op === "start"),
      false,
    );
  });

  it("migrates a sole legacy scope once and preserves a duplicate until its role is explicitly changed", async () => {
    const rows = [
      { session_id: "older", gatherer: "g", role: "coordinator", created_at: "2020-01-01" },
      { session_id: "newer", gatherer: "g", role: "coordinator", created_at: "2020-02-01" },
      { session_id: "other", gatherer: "h", role: "coordinator", created_at: "2020-03-01" },
    ];
    const old = { all: false, agents: [], groups: ["g"], label: "g" };
    const { places, agents } = platform({ rows, answer: (op) => (op === "scopes" ? { older: old } : undefined) });
    const g = `folder:${mk({ places }, "Work")}`;
    const h = `folder:${mk({ places }, "Other")}`;
    places.kept.setGroup(g, "g");
    places.kept.setGroup(h, "h");
    places.over.setOver("newer", g);

    const scopes = await places.coordinators.follow();
    assert.deepEqual(scopes.older, old);
    assert.deepEqual(places.over.overs(), { newer: g, other: h });
    assert.equal((await places.startCoordinator("g")).session_id, "newer");
    assert.equal((await places.startCoordinator(g)).session_id, "newer");
    const calls = agents.asked.filter(([op]) => ["start", "stop", "set_role", "set_scope"].includes(op));
    await places.coordinators.follow();
    assert.deepEqual(
      agents.asked.filter(([op]) => ["start", "stop", "set_role", "set_scope"].includes(op)),
      calls,
    );

    rows[0].role = "";
    assert.equal((await places.startCoordinator("group:g")).session_id, "newer");
    assert.deepEqual(places.over.overs(), { newer: g, other: h });
  });

  it("refuses an ambiguous group and preserves its unresolved legacy scope", async () => {
    const rows = [{ session_id: "older", gatherer: "g", role: "coordinator" }];
    const { places } = platform({ rows });
    for (const name of ["One", "Two"]) places.kept.setGroup(`folder:${mk({ places }, name)}`, "g");
    await assert.rejects(places.startCoordinator("g"), /no unique folder/);
    await places.coordinators.follow();
    assert.deepEqual(places.over.overs(), {});
  });
});
