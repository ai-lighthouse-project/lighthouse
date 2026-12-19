// (1.32) apps.use and apps.call through the fake platform: an instance of another app given and kept, its tool called as
// the app (the test's answer), a tool not given an error result, and an instance never given refused.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { appsOf, FakePlatform } from "./testing.ts";
import { manifestOf } from "./manifest.ts";

type Result = { instance: { id: string }; link: string; content: { text: string }[]; isError: boolean };
type Calls = {
  _apps_use: (i: unknown, a: unknown) => Result;
  _apps_call: (i: unknown, a: unknown) => Promise<Result>;
};

const manifest = manifestOf({ name: "twit", label: "Twit", version: "1", capabilities: { uses: ["pagey"] } });
const inst = { id: "t1", app: "twit", gatherer: "g", folder: "/w", title: "", data: {}, name: "" };

describe("another app used (1.32)", () => {
  it("gives an instance, keeps it, and calls its tool as the app", async () => {
    const fake = new FakePlatform("twit", manifest);
    const p = fake as unknown as Calls;
    const got = p._apps_use(inst, { app: "pagey" });
    assert.equal(got.instance.id, "pagey-1");
    assert.equal(got.link, "ag://pagey?instance=pagey-1");
    assert.equal(p._apps_use(inst, { app: "pagey", kept: "pagey-1" }).instance.id, "pagey-1");
    appsOf(fake).tools.pagey = { who: (args, caller) => ({ saw: caller.app, say: args.say }) };
    const result = await p._apps_call(inst, { app: "pagey", target: "pagey-1", tool: "who", args: { say: "hi" } });
    assert.deepEqual(JSON.parse(result.content[0].text), { saw: "twit", say: "hi" });
    assert.equal(appsOf(fake).calls[0][4].app_instance, "t1");
    assert.equal((await p._apps_call(inst, { app: "pagey", target: "pagey-1", tool: "nope" })).isError, true);
    await assert.rejects(p._apps_call(inst, { app: "pagey", target: "pagey-9", tool: "who" }));
  });
});
