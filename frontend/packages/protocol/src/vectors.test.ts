// The interface's test vectors of the wire (lighthouse/platform/protocols/vectors/wire.json, the bar any
// implementation passes: the interface's README.md), run against the protocol's core: each message packed as its line
// and blob and read back, each frame and a stream of them however cut, whether two versions work together; and the
// definition's error kinds, the core's KINDS.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { compatible, FrameReader, frameBytes, KINDS, pack, unpack } from "./index.ts";

const PROTOCOLS = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols");
const read = (rel: string): Record<string, unknown> => JSON.parse(fs.readFileSync(path.join(PROTOCOLS, rel), "utf8"));
const wire = read("vectors/wire.json") as unknown as Wire;

interface Wire {
  messages: { about: string; message: unknown; line: string; blob?: B64 }[];
  frames: { about: string; head: Record<string, unknown>; data: B64 | null; wire: B64 }[];
  frames_stream: B64;
  versions: { mine: string; theirs: string | null; work_together: boolean }[];
}
type B64 = { $base64: string };

const bytes = (v: B64): Uint8Array => new Uint8Array(Buffer.from(v.$base64, "base64"));
/** A vector's value with each {"$base64": ...} its bytes. */
const unb64 = (v: unknown): unknown => {
  if (Array.isArray(v)) return v.map(unb64);
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (Object.keys(o).length === 1 && typeof o.$base64 === "string") return bytes(o as B64);
    return Object.fromEntries(Object.entries(o).map(([k, x]) => [k, unb64(x)]));
  }
  return v;
};

describe("the wire's vectors", () => {
  it("each message goes as its line and its blob, and is read back", () => {
    for (const c of wire.messages) {
      const message = unb64(c.message);
      const [value, blob] = pack(message);
      assert.equal(JSON.stringify(value), c.line, c.about);
      assert.deepEqual(blob, c.blob ? bytes(c.blob) : null, c.about);
      const { bytes: n, ...got } = JSON.parse(c.line) as Record<string, unknown>; // (its "bytes": the blob's size)
      assert.equal(n, c.blob ? bytes(c.blob).length : undefined, c.about);
      assert.deepEqual(unpack(got, c.blob ? bytes(c.blob) : new Uint8Array(0)), message, c.about);
    }
  });

  it("each frame as its bytes, and a stream of them read back however it is cut", () => {
    const all = wire.frames.map((c) => ({ head: c.head, data: c.data ? bytes(c.data) : null }));
    for (const [i, c] of wire.frames.entries())
      assert.deepEqual(frameBytes(all[i].head, all[i].data), bytes(c.wire), c.about);
    const stream = bytes(wire.frames_stream);
    for (let cut = 0; cut <= stream.length; cut++) {
      const r = new FrameReader();
      assert.deepEqual([...r.push(stream.subarray(0, cut)), ...r.push(stream.subarray(cut))], all);
      assert.equal(r.whole, true);
    }
  });

  it("two versions work together within a major", () => {
    for (const c of wire.versions)
      if (c.theirs !== null && /^\d+\.\d+$/.test(c.theirs))
        assert.equal(compatible(c.mine, c.theirs), c.work_together, `${c.mine} ${c.theirs}`);
  });

  it("the error kinds are the definition's", () => {
    const errors = (read("definition.json") as { errors: Record<string, unknown> }).errors;
    assert.deepEqual([...KINDS].sort(), Object.keys(errors).sort());
  });
});
