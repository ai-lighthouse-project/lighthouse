// The protocol on a pipe, against the interface's wire vectors (lighthouse/platform/protocols/vectors/
// wire.json): each message encoded as its line, a newline and its blob, and read back from those bytes however they are
// cut -- many in one piece, one in many.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { encode, LineReader } from "./wire.ts";

const PROTOCOLS = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols");
type B64 = { $base64: string };
const wire = JSON.parse(fs.readFileSync(path.join(PROTOCOLS, "vectors/wire.json"), "utf8")) as {
  messages: { about: string; message: unknown; line: string; blob?: B64 }[];
};
const bytes = (v: B64): Uint8Array => new Uint8Array(Buffer.from(v.$base64, "base64"));
const unb64 = (v: unknown): unknown => {
  if (Array.isArray(v)) return v.map(unb64);
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    if (Object.keys(o).length === 1 && typeof o.$base64 === "string") return bytes(o as B64);
    return Object.fromEntries(Object.entries(o).map(([k, x]) => [k, unb64(x)]));
  }
  return v;
};
const join = (parts: Uint8Array[]): Uint8Array => new Uint8Array(Buffer.concat(parts));

describe("a message on a pipe", () => {
  it("is its line, a newline, then its blob", () => {
    for (const c of wire.messages) {
      const blob = c.blob ? bytes(c.blob) : new Uint8Array(0);
      assert.deepEqual(
        encode(unb64(c.message) as Record<string, unknown>),
        join([Buffer.from(c.line + "\n"), blob]),
        c.about,
      );
    }
  });

  it("is read back however the bytes are cut", () => {
    const all = join(wire.messages.map((c) => encode(unb64(c.message) as Record<string, unknown>)));
    const want = wire.messages.map((c) => unb64(c.message));
    for (const size of [all.length, 1, 7]) {
      const r = new LineReader();
      const got = [];
      for (let at = 0; at < all.length; at += size) got.push(...r.push(all.subarray(at, at + size)));
      assert.deepEqual(got, want, `cut every ${size} bytes`);
      assert.ok(r.whole);
    }
  });

  it("refuses what is not the protocol", () => {
    assert.throws(() => new LineReader().push(Buffer.from("hello there\n")), /not JSON/);
    assert.throws(() => new LineReader().push(Buffer.from("[1]\n")), /not a message/);
  });
});
