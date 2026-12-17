// (1.15) A tool that waits (its manifest's `waits`): its argument bounded at WAITS_MOST -- agents call again to wait on
// -- and its backend given that long and a minute more to answer; any other tool's call as before.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { Manifest } from "@lighthouse/protocol";
import { Tools, WAITS_CALL_WAIT, WAITS_MOST } from "../src/apps/tools.ts";
import type { Instance, ToolResult } from "../src/interfaces/apps.ts";
import type { Live } from "../src/apps/live.ts";

const tool = (name: string, more: Record<string, unknown> = {}) => ({
  name,
  description: "d",
  input_schema: { type: "object", properties: { seconds: { type: "number" } } },
  handled_by: "backend",
  respond: true,
  reply: "Done.",
  ...more,
});
const manifest = {
  name: "lighthouse",
  label: "Lighthouse",
  tools: [tool("actors_wait", { waits: "seconds" }), tool("other")],
};
const inst = { id: "i1", app: "lighthouse", gatherer: "" } as unknown as Instance;

describe("apps/tools.ts: a tool that waits (1.15)", () => {
  it("bounds its argument at WAITS_MOST and gives its backend that long and a minute more", async () => {
    const calls: [string, Record<string, unknown>, number | undefined][] = [];
    const tools = new Tools(
      {
        need: () => ({ manifest: manifest as unknown as Manifest }),
        backend: async () =>
          ({
            call: async (_i: Instance, t: string, args: Record<string, unknown>, _c: unknown, wait?: number) => {
              calls.push([t, args, wait]);
              return { content: [{ type: "text", text: "ok" }], isError: false } as ToolResult;
            },
          }) as never,
        mayUse: async () => true,
        record: () => undefined,
      },
      {} as Live,
    );
    const caller = { channel: "c1", gatherer: "g" } as never;
    await tools.call("lighthouse", inst, "actors_wait", { seconds: 3600 }, caller, false, true);
    await tools.call("lighthouse", inst, "actors_wait", { seconds: 30 }, caller, false, true);
    await tools.call("lighthouse", inst, "actors_wait", {}, caller, false, true);
    await tools.call("lighthouse", inst, "other", { seconds: 3600 }, caller, false, true);
    assert.deepEqual(calls, [
      ["actors_wait", { seconds: WAITS_MOST }, WAITS_CALL_WAIT],
      ["actors_wait", { seconds: 30 }, WAITS_CALL_WAIT],
      ["actors_wait", {}, WAITS_CALL_WAIT], // (none given: its own default, the app's)
      ["other", { seconds: 3600 }, undefined],
    ]);
    assert.ok(WAITS_CALL_WAIT > WAITS_MOST && WAITS_CALL_WAIT < 900); // (below a harness's 900 s wait on a tool call)
  });
});
