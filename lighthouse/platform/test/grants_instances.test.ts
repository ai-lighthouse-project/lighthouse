// (Step 43, I5a) Grants across the Lighthouse instances of one server: each instance's platform keeps its own Store on
// the server's one lighthouse.db (through its database service), and a grant is used once -- whichever platform claims it
// first (grants.ts's `claim`: a conditional UPDATE), the others refused "a use of it is under way" or "already used".
// Claimed here by several processes at once, as several instances' lighthouse apps would tell one watch.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { describe, it } from "node:test";
import { Grants, TELL_END } from "../src/agents/grants.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";

const SRC = path.resolve(import.meta.dirname, "..", "src");
const TEST = path.resolve(import.meta.dirname);
const PROCESSES = 6;

/** One platform's process: its own Store and Grants on `file`, claiming `token` at `at` (ms) -> what came of it. */
function claimer(file: string, token: string, at: number): Promise<string> {
  const script = `
    const { Store } = await import(${JSON.stringify(pathToFileURL(path.join(SRC, "shared", "store.ts")).href)});
    const { Grants, TELL_END } = await import(${JSON.stringify(pathToFileURL(path.join(SRC, "agents", "grants.ts")).href)});
    const { open } = await import(${JSON.stringify(pathToFileURL(path.join(TEST, "db_service.ts")).href)});
    const grants = new Grants(new Store(${JSON.stringify(file)}, open));
    while (Date.now() < ${at}) await new Promise((r) => setTimeout(r, 1));
    try {
      const g = grants.claim("lighthouse", ${JSON.stringify(token)}, TELL_END, "t1");
      console.log(grants.done(g) ? "used" : "lost");
    } catch (e) {
      console.log("refused: " + e.message);
    }
    process.exit(0);
  `;
  return new Promise((resolve, reject) => {
    const p = spawn(
      process.execPath,
      ["--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
      {
        env: process.env,
        stdio: ["ignore", "pipe", "pipe"],
      },
    );
    let out = "";
    let err = "";
    p.stdout.on("data", (d) => (out += d));
    p.stderr.on("data", (d) => (err += d));
    p.on("error", reject);
    p.on("close", (code) => (code === 0 ? resolve(out.trim().split("\n").pop() || "") : reject(new Error(err))));
  });
}

describe("grants across instances (step 43, I5a)", () => {
  it("a grant claimed by several platforms at once is used once", async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "grants-instances-"));
    const file = path.join(dir, "lighthouse.db");
    const grants = new Grants(new Store(file, open));
    const token = grants.mint("lighthouse", TELL_END, "w1", "t1");
    const at = Date.now() + 2500;
    const got = await Promise.all(Array.from({ length: PROCESSES }, () => claimer(file, token, at)));
    assert.equal(got.filter((g) => g === "used").length, 1, got.join("\n"));
    for (const g of got.filter((x) => x !== "used")) assert.match(g, /^refused: .*(under way|already used)/);
    assert.notEqual(grants.find(token)?.used_at ?? null, null);
  });
});
