// The interface's test vectors of the capability check (lighthouse/platform/protocols/vectors/
// capabilities.json, the bar any implementation passes), run against the protocol's: each call allowed or refused --
// and by which kind -- as the Python check decides it, and installing refused for a system capability alone.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { check, installRefusal, mayInsert, mayRead, type CheckedManifest } from "./index.ts";

const VECTORS = path.resolve(
  import.meta.dirname,
  "../../../../lighthouse/platform/protocols/vectors/capabilities.json",
);
interface Case {
  about: string;
  manifest: CheckedManifest;
  first_party: boolean;
  side?: "backend" | "panel";
  attached?: string[];
  call?: string;
  args?: Record<string, unknown>;
  result: string;
}
const vectors = JSON.parse(fs.readFileSync(VECTORS, "utf8")) as { cases: Case[]; install: Case[] };

/** A vector's value with each {"$base64": ...} its bytes. */
const unb64 = (v: unknown): unknown => {
  if (Array.isArray(v)) return v.map(unb64);
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (Object.keys(o).length === 1 && typeof o.$base64 === "string")
      return new Uint8Array(Buffer.from(o.$base64, "base64"));
    return Object.fromEntries(Object.entries(o).map(([k, x]) => [k, unb64(x)]));
  }
  return v;
};

/** What the check says of a case: "allowed", or the kind it was refused with. */
function result(c: Case): string {
  try {
    check(c.manifest, c.call!, unb64(c.args) as Record<string, unknown>, c.attached, c.side, c.first_party);
    return "allowed";
  } catch (e) {
    return (e as { kind?: string }).kind || "error";
  }
}

describe("the capability check's vectors", () => {
  it("allows or refuses each call as any implementation must", () => {
    assert.ok(vectors.cases.length > 50);
    for (const c of vectors.cases) assert.equal(result(c), c.result, c.about);
  });

  it("refuses installing what asks the system tier's capability, unless it comes with Lighthouse", () => {
    for (const c of vectors.install)
      assert.equal(installRefusal(c.manifest, c.first_party) === null ? "allowed" : "refused", c.result, c.about);
  });

  it("says why, in words", () => {
    const probe = { name: "probe", label: "Probe" };
    assert.throws(
      () => check(probe, "notices.send", { title: "t" }),
      /Probe does not ask for .* \(capabilities\.notify\)/,
    );
    assert.throws(() => check(probe, "agents.view", { channel: "c" }, [], "panel"), /system tier/);
  });

  it("reads and inserts as the manifest says", () => {
    const m = { name: "probe", capabilities: { reads: ["tool_call"] }, events: [{ name: "probe.added" }] };
    assert.deepEqual(
      ["probe.x", "context_stream", "app_opened", "tool_call", "notes.added"].map((t) => mayRead(m, t)),
      [true, true, true, true, false],
    );
    assert.deepEqual(
      ["probe.added", "probe.removed", "environment_update", "app_opened"].map((t) => mayInsert(m, t)),
      [true, false, true, false],
    );
  });
});
