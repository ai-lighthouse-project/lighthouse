import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { RpcClient } from "../../utils/rpc/client.ts";
import { filingClient } from "../src/connections/services/filing_client.ts";
import { InitialFiling } from "../src/relationships/tree/initial_filing.ts";
import type { Home } from "../src/shared/home_folder.ts";

test("keeps pending and declined placement across restart for the exact session and route", async (t) => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "initial-filing-"));
  t.after(() => fs.rmSync(folder, { recursive: true, force: true }));
  const data = path.join(folder, "data");
  fs.mkdirSync(data);
  const home = { folder, data } as Home;
  const role = { role: "copy", copy: "copy-a", server: "/authority" };
  const roleFile = path.join(data, "role.json");
  fs.writeFileSync(roleFile, JSON.stringify(role));
  const actor = { session_id: "actor-a", created_at: "creation", gatherer: "group" };
  const second = { ...actor, session_id: "actor-b" };
  const make = (changed = () => {}) =>
    new InitialFiling(
      home,
      changed,
      () => {},
      () => filingClient(home),
    );
  const initial = make();
  assert.equal(initial.queue(actor, "folder:1"), "queued");
  assert.equal(initial.queue(second, "folder:2"), "queued");

  let outcome: unknown = undefined;
  let acknowledge: (result: unknown) => void = () => {};
  const pendingReply = new Promise((resolve) => {
    acknowledge = resolve;
  });
  const attempts = t.mock.method(RpcClient.prototype, "call", async (_op: string, args: { actor: string }) => {
    if (args.actor === actor.session_id && !outcome) return pendingReply;
    return args.actor === second.session_id ? { state: "declined" } : outcome;
  });
  let changes = 0;
  let changed: () => void = () => {};
  const settled = new Promise<void>((resolve) => {
    changed = resolve;
  });
  const reopened = make(() => {
    if (++changes === 2) changed();
  });
  t.after(() => reopened.stop());
  reopened.start();

  assert.equal(reopened.status(actor), "pending");
  assert.equal(reopened.status(second), "pending");
  assert.equal(reopened.status({ ...actor, created_at: "replacement" }), undefined);
  assert.equal(reopened.status({ ...actor, gatherer: "other" }), undefined);
  fs.writeFileSync(roleFile, JSON.stringify({ ...role, copy: "different" }));
  assert.equal(reopened.status(actor), undefined);
  fs.writeFileSync(roleFile, JSON.stringify(role));

  outcome = { state: "placed" };
  acknowledge(outcome);
  await settled;
  assert.equal(attempts.mock.callCount(), 2);
  assert.equal(make().status(actor), undefined);
  assert.equal(make().status(second), "declined");
});
