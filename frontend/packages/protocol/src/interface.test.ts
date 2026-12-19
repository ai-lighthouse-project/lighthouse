// The interface's data as the protocol has it (interface.gen.ts, made by scripts/gen-interface.mjs: `pnpm
// gen:interface`) is the interface's (lighthouse/platform/protocols/), and the manifest's tables
// made of it name what the Python's do.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import {
  ACCESS,
  ALL,
  CAPABILITIES,
  CAPABILITIES_DATA,
  CAPABILITY_NAMES,
  CONTRIBUTIONS_DATA,
  HOST_PROPERTY_NAMES,
  MANIFEST_SCHEMA,
  NEWER_FLAGS,
  OFFERS,
  parseManifest,
  SLOTS,
  SYSTEM_SLOTS,
  toDict,
} from "./index.ts";

const DATA = path.resolve(import.meta.dirname, "../../../../lighthouse/platform/protocols");
const read = (name: string): unknown => JSON.parse(fs.readFileSync(path.join(DATA, name), "utf8"));

describe("the interface's data", () => {
  it("is the interface's, as it is now: else `pnpm gen:interface`", () => {
    assert.deepEqual(MANIFEST_SCHEMA, read("manifest.schema.json"));
    assert.deepEqual(CAPABILITIES_DATA, read("capabilities.json"));
    assert.deepEqual(CONTRIBUTIONS_DATA, read("contributions.json"));
  });

  it("names the same capabilities in capabilities.json, the schema and the manifest's JSON", () => {
    // (1.6's NEWER_FLAGS, and 1.32's `uses`, are in the JSON only where asked: asked here, every one is)
    const every = { ...Object.fromEntries(NEWER_FLAGS.map((k) => [k, true])), uses: ["other"] };
    const asked = Object.keys(toDict(parseManifest({ name: "p", capabilities: every })).capabilities as object);
    assert.deepEqual(new Set(Object.keys(CAPABILITIES)), new Set(asked));
    // (1.24) the schema has each capability's name now (capabilities.json's `names`) too
    assert.deepEqual(
      new Set(Object.keys(MANIFEST_SCHEMA.$defs.capabilities.properties)),
      new Set([...asked, ...Object.keys(CAPABILITY_NAMES)]),
    );
  });

  it("has the manifest's tables as the Python's", () => {
    // (1.13) every access but "all" has an older name
    assert.deepEqual(new Set([...Object.values(OFFERS), ALL]), new Set(ACCESS));
    assert.deepEqual(
      new Set(HOST_PROPERTY_NAMES),
      new Set(MANIFEST_SCHEMA.$defs.event_property_name.allOf[1].not.enum),
    );
    assert.deepEqual(
      SYSTEM_SLOTS,
      SLOTS.filter((s) => s !== "panel"),
    );
  });
});
