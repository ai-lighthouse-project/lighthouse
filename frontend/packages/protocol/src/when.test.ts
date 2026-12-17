// The interface's vectors of a contribution's `when` (lighthouse/platform/protocols/vectors/
// contributions.json), run against the protocol's: each parsed or refused, and holding or not, as the Python decides.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { factsOf, holds, parseWhen } from "./index.ts";

const VECTORS = path.resolve(
  import.meta.dirname,
  "../../../../lighthouse/platform/protocols/vectors/contributions.json",
);
const POINTS = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols/contributions.json");
interface Case {
  about: string;
  when: string;
  point: string;
  facts?: Record<string, unknown>;
  holds?: boolean;
  refused?: boolean;
}
const vectors = JSON.parse(fs.readFileSync(VECTORS, "utf8")) as { when: Case[] };
const points = JSON.parse(fs.readFileSync(POINTS, "utf8")) as { points: Record<string, { facts: object }> };

/** Why a `when` is none at `point` (not one, or naming a fact the point has not got), or "". */
function refusal(when: string, point: string): string {
  try {
    const known = Object.keys(points.points[point]?.facts || {});
    const unknown = factsOf(parseWhen(when)).filter((f) => !known.includes(f));
    return unknown.length ? `${unknown.join(", ")}: not a fact of ${point}` : "";
  } catch (e) {
    return (e as Error).message;
  }
}

describe("a contribution's when, as the interface's vectors pin it", () => {
  it("parses, refuses and holds each case as the Python does", () => {
    assert.ok(vectors.when.length > 20);
    for (const c of vectors.when) {
      if (c.refused) {
        assert.ok(refusal(c.when, c.point), c.about);
        continue;
      }
      assert.equal(refusal(c.when, c.point), "", c.about);
      assert.equal(holds(c.when, c.facts || {}), c.holds, c.about);
    }
  });
  it("a when that is none holds not", () => {
    assert.equal(holds("status ==", { status: "idle" }), false);
    assert.deepEqual(parseWhen("  "), { kind: "true" });
  });
});
